"""Properties, operators and the sidebar panel."""
import os

import bpy

from . import fileplayer, live, texture
from .config import IMAGE_NAME, TEX_W, TEX_H, SIM_FPS, SR
from .state import FILE_INFO, LOAD, WARM, LIVE

GROUP_NAME = "AudioLink Sample"


def _source_items(self, context):
    return live.SOURCE_ITEMS


def _source_update(self, context):
    self.source_id = self.source


def _mode_update(self, context):
    if self.mode == 'FILE' and LIVE["active"]:
        live.stop(restore=True, scene=context.scene)
    if self.mode == 'FILE' and not FILE_INFO["path"] and not LOAD["busy"] and self.filepath:
        try:
            fileplayer.load_file_async(self.filepath, context.scene)   # nothing loaded yet
        except Exception as e:
            print("AudioLink: could not load %r: %s" % (self.filepath, e))


class AL_Props(bpy.types.PropertyGroup):
    mode: bpy.props.EnumProperty(
        name="Mode", update=_mode_update, default='FILE',
        items=[('FILE', "Audio File", "Offline, deterministic, follows the timeline (use for rendering)"),
               ('LIVE', "Live Capture", "Analyse system audio in real time")])
    filepath: bpy.props.StringProperty(name="File", subtype='FILE_PATH', default="",
                                       description="Audio file to analyse (wav, mp3, flac, ogg, ...)")
    source: bpy.props.EnumProperty(name="Source", items=_source_items, update=_source_update)
    source_id: bpy.props.StringProperty(default="")


class AL_OT_load_file(bpy.types.Operator):
    bl_idname = "audiolink.load_file"
    bl_label = "Load / Reload File"
    bl_description = "Decode the audio file and add it to the sequencer"

    def execute(self, context):
        p = context.scene.audiolink
        if not p.filepath:
            self.report({'ERROR'}, "Choose an audio file first")
            return {'CANCELLED'}
        try:
            fileplayer.load_file_async(p.filepath, context.scene)
        except Exception as e:
            self.report({'ERROR'}, "Could not load: %s" % e)
            return {'CANCELLED'}
        self.report({'INFO'}, "Loading %s ..." % os.path.basename(bpy.path.abspath(p.filepath)))
        return {'FINISHED'}


class AL_OT_refresh_sources(bpy.types.Operator):
    bl_idname = "audiolink.refresh_sources"
    bl_label = "Refresh Sources"
    bl_description = "Re-scan audio devices and running apps"

    def execute(self, context):
        p = context.scene.audiolink
        live.refresh_sources()
        try:
            p.source = p.source_id or live.default_source()
        except TypeError:
            p.source = live.default_source()
        self.report({'INFO'}, "%d sources" % len(live.SOURCE_ITEMS))
        return {'FINISHED'}


class AL_OT_live_toggle(bpy.types.Operator):
    bl_idname = "audiolink.live_toggle"
    bl_label = "Start / Stop Live"

    def execute(self, context):
        p = context.scene.audiolink
        if LIVE["active"]:
            live.stop(restore=True, scene=context.scene)
            return {'FINISHED'}
        try:
            live.start(context.scene, p.source_id or live.default_source())
        except Exception as e:
            self.report({'ERROR'}, "Live capture failed: %s" % e)
            return {'CANCELLED'}
        return {'FINISHED'}


def build_sample_group():
    """Node group: (Column 0-127, Row 0-63) -> Color + Value of that AudioLink pixel."""
    ng = bpy.data.node_groups.get(GROUP_NAME)
    if ng is not None:
        return ng
    ng = bpy.data.node_groups.new(GROUP_NAME, 'ShaderNodeTree')
    itf = ng.interface
    itf.new_socket("Column", in_out='INPUT', socket_type='NodeSocketFloat').default_value = 0.0
    itf.new_socket("Row", in_out='INPUT', socket_type='NodeSocketFloat').default_value = 0.0
    itf.new_socket("Color", in_out='OUTPUT', socket_type='NodeSocketColor')
    itf.new_socket("Value", in_out='OUTPUT', socket_type='NodeSocketFloat')
    n = ng.nodes
    gi = n.new("NodeGroupInput"); gi.location = (-700, 0)
    go = n.new("NodeGroupOutput"); go.location = (500, 0)

    def half_div(label, y, div):
        a = n.new("ShaderNodeMath"); a.operation = 'ADD'; a.inputs[1].default_value = 0.5
        a.location = (-500, y); a.label = label + " + 0.5"
        d = n.new("ShaderNodeMath"); d.operation = 'DIVIDE'; d.inputs[1].default_value = div
        d.location = (-330, y); d.label = "/ %d" % div
        ng.links.new(a.outputs[0], d.inputs[0])
        return a, d
    ca, cd = half_div("Column", 120, TEX_W)
    ra, rd = half_div("Row", -80, TEX_H)
    ng.links.new(gi.outputs["Column"], ca.inputs[0])
    ng.links.new(gi.outputs["Row"], ra.inputs[0])
    comb = n.new("ShaderNodeCombineXYZ"); comb.location = (-150, 0)
    ng.links.new(cd.outputs[0], comb.inputs["X"])
    ng.links.new(rd.outputs[0], comb.inputs["Y"])
    tex = n.new("ShaderNodeTexImage"); tex.location = (60, 0)
    tex.interpolation = 'Closest'; tex.extension = 'EXTEND'
    tex.image = texture.get_image()
    ng.links.new(comb.outputs[0], tex.inputs["Vector"])
    sep = n.new("ShaderNodeSeparateColor"); sep.location = (300, -120)
    ng.links.new(tex.outputs["Color"], sep.inputs[0])
    ng.links.new(tex.outputs["Color"], go.inputs["Color"])
    ng.links.new(sep.outputs[0], go.inputs["Value"])
    return ng


class AL_OT_add_sample_group(bpy.types.Operator):
    bl_idname = "audiolink.add_sample_group"
    bl_label = "Create 'AudioLink Sample' Node Group"
    bl_description = ("Create a reusable shader node group that reads one AudioLink pixel "
                      "(Column 0-127, Row 0-63). Add it from Add > Group in any material")

    def execute(self, context):
        texture.get_image()
        build_sample_group()
        self.report({'INFO'}, "Node group '%s' ready: Add > Group in the Shader Editor" % GROUP_NAME)
        return {'FINISHED'}


class AL_PT_panel(bpy.types.Panel):
    bl_label = "AudioLink"
    bl_idname = "AL_PT_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "AudioLink"

    def draw(self, context):
        lay = self.layout; p = context.scene.audiolink
        lay.prop(p, "mode", expand=True)
        if p.mode == 'FILE':
            lay.prop(p, "filepath", text="")
            lay.operator("audiolink.load_file", icon='FILE_REFRESH')
            if LOAD["busy"]:
                lay.label(text="Loading ...", icon='TIME')
            elif FILE_INFO["error"]:
                lay.label(text=FILE_INFO["error"][:60], icon='ERROR')
            elif FILE_INFO["path"]:
                lay.label(text="%s  (%.0f s)" % (os.path.basename(FILE_INFO["path"]), FILE_INFO["seconds"]),
                          icon='SOUND')
                if FILE_INFO["catchup"] > 0:
                    lay.label(text="Syncing to playhead %d%%" % (100 * FILE_INFO["catchup"]), icon='TIME')
                elif WARM["st"] is not None and not WARM["done"]:
                    kend = max(int(len(fileplayer.Lp) / SR * SIM_FPS) - 1, 1)
                    lay.label(text="Caching for fast seeking %d%%" % (100 * WARM["st"]["k"] / kend),
                              icon='SORTTIME')
            else:
                lay.label(text="No file loaded", icon='INFO')
        else:
            why = live.unavailable_reason()
            if why:
                col = lay.column(align=True)
                col.label(text="Live capture unavailable", icon='ERROR')
                col.label(text=why[:70])
            else:
                row = lay.row(align=True)
                row.prop(p, "source", text="")
                row.operator("audiolink.refresh_sources", text="", icon='FILE_REFRESH')
                if LIVE["active"]:
                    lay.operator("audiolink.live_toggle", text="Stop Live", icon='PAUSE')
                    lay.label(text="%.0f updates/s   level %.2f" % (LIVE["fps"], LIVE["level"]), icon='REC')
                else:
                    lay.operator("audiolink.live_toggle", text="Start Live", icon='PLAY')
            if LIVE["error"]:
                lay.label(text=LIVE["error"][:60], icon='ERROR')
        lay.separator()
        lay.operator("audiolink.add_sample_group", icon='NODETREE')
        lay.label(text="Image: '%s' (%dx%d)" % (IMAGE_NAME, TEX_W, TEX_H))


CLASSES = (AL_Props, AL_OT_load_file, AL_OT_refresh_sources, AL_OT_live_toggle,
           AL_OT_add_sample_group, AL_PT_panel)
