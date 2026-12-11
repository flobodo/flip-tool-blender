bl_info = {
    "name": "Armature Flip & Reset",
    "author": "caio",
    "version": (1, 10, 0),
    "blender": (4, 4, 0),
    "location": "View3D > Barra lateral (N) > Flip Tool",
    "description": "1 clique: gira o 'Armature' 180 no Z global, copia a animação para o 'armature' (Rokoko retarget) e finaliza o loop. Compatível com Blender 4.4 e 5.0",
    "category": "Rigging",
}

import bpy
import math
import mathutils

ARMATURE_NAME = "Armature"          # source (A maiusculo) - o que foi flipado
TARGET_ARMATURE_NAME = "armature"   # target (a minusculo) - Rokoko retarget
TARGET_FRAME = 0

# (nome_do_bone, graus) rotacao no LOCAL Z do proprio bone
ARM_ROTATIONS = [
    ("LeftUpperArm", -90.0),
    ("RightUpperArm", 90.0),
]

# bones do target (armature minusculo) que tem o Z Location abaixado
FOOT_BONES = ["r.foot ball", "l.foot ball"]
# quanto descer os keyframes de Z Location no eixo Y (valor) do graph editor
Z_LOCATION_OFFSET = -0.24

# ---- Aim Space Switching (plugin de terceiro) ----
AIMSPACE_BONE = "UpperTorso"     # bone selecionado antes do aimspace
AIMSPACE_DISTANCE = 2.0          # Target Empty Distance
AIMSPACE_AXIS = 'Y'              # Aim Axis
AIMSPACE_WORLD_TRANSLATION = False  # Also convert translation to world space
# id do operator do botao "Aimspace" (ex: "pose.aimspace"). PREENCHER com o
# valor real (hover no botao Aimspace + Ctrl+C = Copy Python Command).
AIMSPACE_OP_ID = "animation.aimspace_rot"
# quanto mover o empty criado no LOCAL Y (aplicado nos 2 keyframes)
MOVE_EMPTY_LOCAL_Y = 1.5
# paths das propriedades do painel (ajustar conforme o addon). Deixe None se o
# operator ja receber as opcoes como argumentos.
AIMSPACE_DISTANCE_PROP = None    # ex: ("scene", "aimspace_distance")
AIMSPACE_AXIS_PROP = None
AIMSPACE_WORLD_PROP = None


def _fcurves(obj):
    """Colecao de fcurves da action ativa do objeto, ou None.
    Blender <= 4.x: action.fcurves. Blender 5.0+: action.fcurves foi removido,
    as curvas ficam no channelbag do slot (layers > strips > channelbag)."""
    ad = obj.animation_data
    if ad is None or ad.action is None:
        return None
    action = ad.action
    if hasattr(action, "fcurves"):
        return action.fcurves
    slot = getattr(ad, "action_slot", None)
    if slot is None:
        return None
    for layer in action.layers:
        for strip in layer.strips:
            cb = strip.channelbag(slot)
            if cb is not None:
                return cb.fcurves
    return None


def _select_bone(pbone, state):
    """Seleciona/deseleciona um pose bone. No 5.0 a selecao saiu do Bone e
    foi pro PoseBone."""
    if hasattr(pbone, "select"):
        pbone.select = state
    else:
        pbone.bone.select = state


def _strip_object_transform_fcurves(obj):
    """Remove fcurves de transform do PROPRIO objeto (location/rotation/scale),
    sem tocar nas dos pose bones. Evita que uma fcurve de rotacao no objeto
    sobrescreva o flip de 180 na reavaliacao da animacao."""
    fcs = _fcurves(obj)
    if fcs is None:
        return
    obj_paths = {"location", "rotation_euler", "rotation_quaternion",
                 "rotation_axis_angle", "scale", "delta_rotation_euler",
                 "delta_location"}
    doomed = [fc for fc in fcs if fc.data_path in obj_paths]
    for fc in doomed:
        fcs.remove(fc)


def _rotate_object_180_global_z(obj):
    """Rotaciona o objeto 180 no Global Z em torno da propria origem (igual R Z 180)."""
    loc = obj.matrix_world.translation.copy()
    rot = mathutils.Matrix.Rotation(math.radians(180.0), 4, 'Z')
    # conjuga pela translacao pra girar em torno da origem do objeto, nao do mundo
    m = mathutils.Matrix.Translation(loc) @ rot @ mathutils.Matrix.Translation(-loc)
    obj.matrix_world = m @ obj.matrix_world


def _key_bone_rotation(pbone):
    """Insere keyframe da rotacao do bone conforme o rotation_mode."""
    if pbone.rotation_mode == 'QUATERNION':
        pbone.keyframe_insert(data_path="rotation_quaternion", frame=TARGET_FRAME)
    elif pbone.rotation_mode == 'AXIS_ANGLE':
        pbone.keyframe_insert(data_path="rotation_axis_angle", frame=TARGET_FRAME)
    else:
        pbone.keyframe_insert(data_path="rotation_euler", frame=TARGET_FRAME)


def _reset_and_key_pose(obj):
    """No Pose Mode, zera loc+rot de todos os bones e insere keyframe."""
    for pbone in obj.pose.bones:
        pbone.location = (0.0, 0.0, 0.0)
        pbone.rotation_euler = (0.0, 0.0, 0.0)
        pbone.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pbone.rotation_axis_angle = (0.0, 0.0, 1.0, 0.0)

        pbone.keyframe_insert(data_path="location", frame=TARGET_FRAME)
        _key_bone_rotation(pbone)


def _rotate_bone_local_z_and_key(obj, bone_name, degrees):
    """Rotaciona o bone no proprio LOCAL Z (igual R Z Z) e re-keyframa a rotacao."""
    pbone = obj.pose.bones.get(bone_name)
    if pbone is None:
        return False
    rot = mathutils.Matrix.Rotation(math.radians(degrees), 4, 'Z')
    pbone.matrix_basis = pbone.matrix_basis @ rot
    _key_bone_rotation(pbone)
    return True


def _rokoko_retarget(context):
    """Roda o retargeting do addon Rokoko: source=Armature, target=armature,
    build bone list, Use Pose=Current, retarget animation.
    Retorna None se OK, ou string de erro."""
    scene = context.scene
    if not hasattr(scene, "rsl_retargeting_armature_source"):
        return "Addon Rokoko não instalado/ativo (rsl_retargeting_* ausente)"

    src = bpy.data.objects.get(ARMATURE_NAME)
    tgt = bpy.data.objects.get(TARGET_ARMATURE_NAME)
    if src is None:
        return "Origem '%s' não encontrada" % ARMATURE_NAME
    if tgt is None:
        return "Destino '%s' não encontrado" % TARGET_ARMATURE_NAME

    # source e target
    scene.rsl_retargeting_armature_source = src
    scene.rsl_retargeting_armature_target = tgt

    # build bone list
    bpy.ops.rsl.build_bone_list()

    # Use Pose: Current
    scene.rsl_retargeting_use_pose = 'CURRENT'

    # retarget animation
    bpy.ops.rsl.retarget_animation()
    return None


def _offset_target_foot_z(context):
    """No target 'armature': seleciona r.foot ball + l.foot ball no pose mode e
    desce os keyframes de Z Location em Z_LOCATION_OFFSET (eixo Y do graph).
    Retorna None se OK, ou string de erro."""
    tgt = bpy.data.objects.get(TARGET_ARMATURE_NAME)
    if tgt is None:
        return "Destino '%s' não encontrado" % TARGET_ARMATURE_NAME

    # foca no target
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.select_all(action='DESELECT')
    tgt.select_set(True)
    context.view_layer.objects.active = tgt

    # pose mode + seleciona os 2 foot balls
    bpy.ops.object.mode_set(mode='POSE')
    for pb in tgt.pose.bones:
        _select_bone(pb, False)
    sel_missing = []
    for name in FOOT_BONES:
        pb = tgt.pose.bones.get(name)
        if pb:
            _select_bone(pb, True)
        else:
            sel_missing.append(name)

    # offset das fcurves de Z Location
    fcurves = _fcurves(tgt)
    if fcurves is None:
        return "Destino sem animação (action)"

    fc_missing = []
    for name in FOOT_BONES:
        dp = 'pose.bones["%s"].location' % name
        fc = fcurves.find(dp, index=2)  # index 2 = Z
        if fc is None:
            fc_missing.append(name)
            continue
        for kp in fc.keyframe_points:
            kp.co.y += Z_LOCATION_OFFSET
            kp.handle_left.y += Z_LOCATION_OFFSET
            kp.handle_right.y += Z_LOCATION_OFFSET
        fc.update()

    problems = []
    if sel_missing:
        problems.append("bones não achados: " + ", ".join(sel_missing))
    if fc_missing:
        problems.append("curva de Location Z não achada: " + ", ".join(fc_missing))
    return "; ".join(problems) if problems else None


LOOP_SRC_FRAME = 3       # frame que sera copiado pro fim (fecha o loop)
LOOP_PASTE_GAP = 10      # colar 10 frames depois do ultimo frame
TRIM_FRAMES = {0, 1, 2}  # frames apagados de todos os bones


def _loop_and_trim(context):
    """No target 'armature': copia o frame 3 de todos os bones e cola em
    (ultimo_frame + 10); limita a timeline de 3 ate esse frame; e apaga os
    keyframes dos frames 0,1,2 de todos os bones.
    Retorna None se OK, ou string de erro."""
    tgt = bpy.data.objects.get(TARGET_ARMATURE_NAME)
    if tgt is None:
        return "Destino '%s' não encontrado" % TARGET_ARMATURE_NAME
    fcurves = _fcurves(tgt)
    if fcurves is None:
        return "Destino sem animação (action)"
    if not len(fcurves):
        return "Action sem curvas"

    # ultimo frame possivel (maior co.x de todos os keyframes)
    last_frame = None
    for fc in fcurves:
        for kp in fc.keyframe_points:
            x = kp.co.x
            if last_frame is None or x > last_frame:
                last_frame = x
    if last_frame is None:
        return "Action sem keyframes"
    last_frame = int(round(last_frame))
    paste_frame = last_frame + LOOP_PASTE_GAP

    # copia o valor do frame 3 de cada fcurve e cola no paste_frame
    for fc in fcurves:
        val = None
        for kp in fc.keyframe_points:
            if int(round(kp.co.x)) == LOOP_SRC_FRAME:
                val = kp.co.y
                break
        if val is None:
            val = fc.evaluate(LOOP_SRC_FRAME)
        fc.keyframe_points.insert(paste_frame, val, options={'FAST'})
        fc.update()

    # apaga keyframes dos frames 0,1,2 de todos os bones
    # remove por indice em ordem reversa: remover por referencia reindexa o
    # array e invalida os outros kp (foi o que deixava o frame 1 pra tras)
    for fc in fcurves:
        pts = fc.keyframe_points
        for i in range(len(pts) - 1, -1, -1):
            if int(round(pts[i].co.x)) in TRIM_FRAMES:
                pts.remove(pts[i])
        fc.update()

    # limita a timeline: de 3 ate o frame colado
    scene = context.scene
    scene.frame_start = LOOP_SRC_FRAME
    scene.frame_end = paste_frame
    scene.frame_current = LOOP_SRC_FRAME
    return None


def _set_all_bezier(context):
    """Poe todos os keyframes do target em interpolation mode BEZIER.
    Retorna None se OK, ou string de erro."""
    tgt = bpy.data.objects.get(TARGET_ARMATURE_NAME)
    if tgt is None:
        return "Destino '%s' não encontrado" % TARGET_ARMATURE_NAME
    fcurves = _fcurves(tgt)
    if fcurves is None:
        return "Destino sem animação (action)"
    for fc in fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = 'BEZIER'
        fc.update()
    return None


def _key_all_bones_endpoints(context):
    """Garante keyframe (loc+rot+scale) no primeiro e ultimo frame da timeline
    (frame_start/frame_end) em TODOS os pose bones do target, mesmo os que nao
    tinham animacao nenhuma.
    Retorna None se OK, ou string de erro."""
    tgt = bpy.data.objects.get(TARGET_ARMATURE_NAME)
    if tgt is None:
        return "Destino '%s' não encontrado" % TARGET_ARMATURE_NAME

    scene = context.scene
    f0 = int(scene.frame_start)
    f1 = int(scene.frame_end)

    for f in (f0, f1):
        # frame_set pra keyframe_insert gravar o valor correto naquele frame
        scene.frame_set(f)
        for pb in tgt.pose.bones:
            pb.keyframe_insert(data_path="location", frame=f)
            if pb.rotation_mode == 'QUATERNION':
                pb.keyframe_insert(data_path="rotation_quaternion", frame=f)
            elif pb.rotation_mode == 'AXIS_ANGLE':
                pb.keyframe_insert(data_path="rotation_axis_angle", frame=f)
            else:
                pb.keyframe_insert(data_path="rotation_euler", frame=f)
            pb.keyframe_insert(data_path="scale", frame=f)
    return None


SMOOTH_FACTOR = 0.5  # 50% Gaussian Smooth


def _select_all_target_keys(context):
    """Deixa so o target ativo/selecionado e seleciona todas as fcurves e
    keyframes dele. Retorna (tgt, None) ou (None, erro)."""
    tgt = bpy.data.objects.get(TARGET_ARMATURE_NAME)
    if tgt is None:
        return None, "Destino '%s' não encontrado" % TARGET_ARMATURE_NAME
    fcurves = _fcurves(tgt)
    if fcurves is None:
        return None, "Destino sem animação (action)"

    if context.object and context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.select_all(action='DESELECT')
    tgt.select_set(True)
    context.view_layer.objects.active = tgt

    # seleciona TODOS os pose bones (senao o filtro "only selected" do graph
    # editor esconde as fcurves dos bones nao selecionados)
    for pb in tgt.pose.bones:
        _select_bone(pb, True)

    for fc in fcurves:
        fc.select = True
        fc.hide = False
        for kp in fc.keyframe_points:
            kp.select_control_point = True
            kp.select_left_handle = True
            kp.select_right_handle = True
    return tgt, None


def _run_in_graph_editor(context, op_callable):
    """Roda op_callable() com um GRAPH_EDITOR no context (convertendo uma area
    temporariamente se preciso). Retorna None ou string de erro."""
    screen = context.screen
    area = next((a for a in screen.areas if a.type == 'GRAPH_EDITOR'), None)
    temp_changed = False
    old_type = None
    if area is None:
        area = max(screen.areas, key=lambda a: a.width * a.height)
        old_type = area.type
        area.type = 'GRAPH_EDITOR'
        temp_changed = True

    region = next((r for r in area.regions if r.type == 'WINDOW'), None)

    # desliga o filtro "Only Show Selected" pra pegar as fcurves de TODOS os
    # bones, nao so os selecionados
    space = area.spaces.active
    old_only_sel = None
    try:
        old_only_sel = space.dopesheet.show_only_selected
        space.dopesheet.show_only_selected = False
    except Exception:
        old_only_sel = None

    try:
        with context.temp_override(window=context.window, area=area, region=region):
            op_callable()
    except Exception as e:
        return str(e)
    finally:
        if old_only_sel is not None:
            try:
                space.dopesheet.show_only_selected = old_only_sel
            except Exception:
                pass
        if temp_changed:
            area.type = old_type
    return None


def _gaussian_smooth(context):
    """Seleciona todos os keyframes do target e aplica Smooth (Gaussian) em
    SMOOTH_FACTOR. Retorna None se OK, ou string de erro."""
    tgt, err = _select_all_target_keys(context)
    if err:
        return err
    err = _run_in_graph_editor(
        context, lambda: bpy.ops.graph.gaussian_smooth(factor=SMOOTH_FACTOR))
    return "Suavização gaussiana falhou: " + err if err else None


def _make_cyclic(context):
    """Seleciona todas as fcurves do target e aplica Make Cyclic (F-Modifier)
    em todas. Retorna None se OK, ou string de erro."""
    tgt, err = _select_all_target_keys(context)
    if err:
        return err
    err = _run_in_graph_editor(
        context, lambda: bpy.ops.graph.extrapolation_type(type='MAKE_CYCLIC'))
    return "Tornar cíclico falhou: " + err if err else None


class ARMFLIP_OT_flip_reset(bpy.types.Operator):
    bl_idname = "armflip.flip_reset"
    bl_label = "Flipar e Copiar Animação"
    bl_description = "Seleciona o 'Armature', gira 180 no Z global, gira os braços, copia a animação para o 'armature' (Rokoko retarget) e finaliza o loop (sem reset Alt+R/Alt+G)"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obj = bpy.data.objects.get(ARMATURE_NAME)
        if obj is None:
            self.report({'ERROR'}, "Objeto 'Armature' não encontrado")
            return {'CANCELLED'}
        if obj.type != 'ARMATURE':
            self.report({'ERROR'}, "'Armature' não é um objeto do tipo ARMATURE")
            return {'CANCELLED'}

        # desliga o auto-key durante o processo (religa no fim); senao ele cria
        # fcurve de rotacao no objeto que sobrescreve o flip
        ts = context.scene.tool_settings
        ts.use_keyframe_insert_auto = False

        # garante object mode antes de mexer
        if context.object and context.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        # seleciona so o Armature
        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        context.view_layer.objects.active = obj

        # frame 0 ANTES do flip (senao a reavaliacao sobrescreve a rotacao)
        context.scene.frame_set(TARGET_FRAME)

        # remove fcurves de transform do objeto (nao dos bones) pra nao brigar
        _strip_object_transform_fcurves(obj)

        # rotaciona 180 Global Z
        _rotate_object_180_global_z(obj)

        # pose mode (sem reset alt+r/alt+g dos bones)
        bpy.ops.object.mode_set(mode='POSE')

        # rotaciona os bones dos bracos no LOCAL Z e re-keyframa
        missing = []
        for bone_name, deg in ARM_ROTATIONS:
            if not _rotate_bone_local_z_and_key(obj, bone_name, deg):
                missing.append(bone_name)

        # volta pro object mode antes do Rokoko
        bpy.ops.object.mode_set(mode='OBJECT')

        # Rokoko retarget: source Armature -> target armature, Current pose
        rokoko_err = _rokoko_retarget(context)

        # target armature: desce Z Location dos foot balls
        foot_err = None
        if not rokoko_err:
            foot_err = _offset_target_foot_z(context)

        # fecha loop (copia frame 3 -> ultimo+10), trima 0/1/2, limita timeline
        loop_err = None
        if not rokoko_err and not foot_err:
            loop_err = _loop_and_trim(context)

        # garante keyframe no 1o e ultimo frame em TODOS os bones
        ends_err = None
        if not rokoko_err and not foot_err and not loop_err:
            ends_err = _key_all_bones_endpoints(context)

        # todos os keyframes em interpolation BEZIER
        bezier_err = None
        if not rokoko_err and not foot_err and not loop_err and not ends_err:
            bezier_err = _set_all_bezier(context)

        # smooth gaussian 50% em todos os keyframes
        smooth_err = None
        if not (rokoko_err or foot_err or loop_err or ends_err or bezier_err):
            smooth_err = _gaussian_smooth(context)

        # make cyclic (F-Modifier) em todas as fcurves
        cyclic_err = None
        if not (rokoko_err or foot_err or loop_err or ends_err or bezier_err or smooth_err):
            cyclic_err = _make_cyclic(context)

        # liga o Auto Keying
        if not (rokoko_err or foot_err or loop_err or ends_err or bezier_err or smooth_err or cyclic_err):
            context.scene.tool_settings.use_keyframe_insert_auto = True

        if missing:
            self.report({'WARNING'}, "Bones dos braços não encontrados: " + ", ".join(missing))
        elif rokoko_err:
            self.report({'WARNING'}, "Flip ok, mas o Rokoko falhou: " + rokoko_err)
        elif foot_err:
            self.report({'WARNING'}, "Rokoko ok, mas o ajuste Z dos pés falhou: " + foot_err)
        elif loop_err:
            self.report({'WARNING'}, "Pés ok, mas o loop/corte falhou: " + loop_err)
        elif ends_err:
            self.report({'WARNING'}, "Loop/corte ok, mas os keyframes das pontas falharam: " + ends_err)
        elif bezier_err:
            self.report({'WARNING'}, "Loop/corte ok, mas o Bezier falhou: " + bezier_err)
        elif smooth_err:
            self.report({'WARNING'}, "Bezier ok, mas a suavização falhou: " + smooth_err)
        elif cyclic_err:
            self.report({'WARNING'}, "Suavização ok, mas o Cíclico falhou: " + cyclic_err)
        else:
            self.report({'INFO'}, "Fluxo completo (até Cíclico + Auto Keying ligado)")
        return {'FINISHED'}


class ARMFLIP_OT_delete_source(bpy.types.Operator):
    bl_idname = "armflip.delete_source"
    bl_label = "Apagar Armature (origem)"
    bl_description = "Apaga o objeto 'Armature' (origem) e todos os objetos filhos dele"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obj = bpy.data.objects.get(ARMATURE_NAME)
        if obj is None:
            self.report({'ERROR'}, "Objeto '%s' não encontrado" % ARMATURE_NAME)
            return {'CANCELLED'}

        # garante object mode
        if context.object and context.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        # Armature + todos os filhos (recursivo)
        to_delete = [obj] + list(obj.children_recursive)

        count = 0
        for o in to_delete:
            try:
                bpy.data.objects.remove(o, do_unlink=True)
                count += 1
            except Exception:
                pass

        self.report({'INFO'}, "Apagados %d objetos (Armature + filhos)" % count)
        return {'FINISHED'}


def _resolve_op(op_id):
    """'pose.aimspace' -> bpy.ops.pose.aimspace, ou None se nao existir."""
    parts = op_id.split(".")
    if len(parts) != 2:
        return None
    mod = getattr(bpy.ops, parts[0], None)
    if mod is None:
        return None
    return getattr(mod, parts[1], None)


def _find_aimspace_ops():
    """Escaneia bpy.ops procurando operators com 'aim' no nome (pra descobrir
    o id certo do botao Aimspace)."""
    hits = []
    for mod_name in dir(bpy.ops):
        try:
            mod = getattr(bpy.ops, mod_name)
            for op_name in dir(mod):
                if 'aim' in op_name.lower():
                    hits.append("%s.%s" % (mod_name, op_name))
        except Exception:
            pass
    return hits


def _trim_action_to_ends(obj):
    """Apaga todos os keyframes do obj menos o primeiro e o ultimo (por fcurve).
    Retorna None ou string de erro."""
    fcurves = _fcurves(obj)
    if fcurves is None:
        return "objeto '%s' sem animação" % obj.name
    for fc in fcurves:
        pts = fc.keyframe_points
        if len(pts) <= 2:
            continue
        xs = [kp.co.x for kp in pts]
        fmin, fmax = min(xs), max(xs)
        # remove por indice em ordem reversa (nao invalidar refs)
        for i in range(len(pts) - 1, -1, -1):
            x = pts[i].co.x
            if x != fmin and x != fmax:
                pts.remove(pts[i])
        # interpolacao BEZIER nos frames que sobraram
        for kp in pts:
            kp.interpolation = 'BEZIER'
        fc.update()
    return None


def _move_empty_local_y(context, empty, dist):
    """Move o empty 'dist' no proprio LOCAL Y, aplicando o delta em TODOS os
    keyframes de location (apos o trim = inicio e fim).
    Retorna None ou string de erro."""
    fcurves = _fcurves(empty)
    if fcurves is None:
        return "empty '%s' sem animação" % empty.name

    loc_fcs = [fcurves.find("location", index=i) for i in range(3)]
    if not any(loc_fcs):
        return "empty '%s' sem curva de location" % empty.name

    # frames que tem key (apos trim, 2)
    frames = set()
    for fc in loc_fcs:
        if fc:
            for kp in fc.keyframe_points:
                frames.add(int(round(kp.co.x)))

    scene = context.scene
    for f in sorted(frames):
        # avalia a rotacao do empty NAQUELE frame pra pegar o eixo local Y
        scene.frame_set(f)
        context.view_layer.update()
        rot = empty.matrix_basis.to_quaternion().to_matrix()  # sem escala
        delta = rot @ mathutils.Vector((0.0, dist, 0.0))
        for i, fc in enumerate(loc_fcs):
            if not fc:
                continue
            for kp in fc.keyframe_points:
                if int(round(kp.co.x)) == f:
                    kp.co.y += delta[i]
                    kp.handle_left.y += delta[i]
                    kp.handle_right.y += delta[i]
            fc.update()
    return None


class ARMFLIP_OT_aimspace(bpy.types.Operator):
    bl_idname = "armflip.aimspace"
    bl_label = "Mira do Tronco (Aim Space)"
    bl_description = ("Seleciona o UpperTorso, roda o Aim Space Switching "
                      "e apara o empty criado deixando só o 1º e o último frame")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        tgt = bpy.data.objects.get(TARGET_ARMATURE_NAME)
        if tgt is None:
            self.report({'ERROR'}, "Destino '%s' não encontrado" % TARGET_ARMATURE_NAME)
            return {'CANCELLED'}

        pb = tgt.pose.bones.get(AIMSPACE_BONE)
        if pb is None:
            self.report({'ERROR'}, "Bone '%s' não encontrado" % AIMSPACE_BONE)
            return {'CANCELLED'}

        # foca no target e seleciona so o UpperTorso no pose mode
        if context.object and context.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.object.select_all(action='DESELECT')
        tgt.select_set(True)
        context.view_layer.objects.active = tgt
        bpy.ops.object.mode_set(mode='POSE')
        for b in tgt.pose.bones:
            _select_bone(b, False)
        _select_bone(pb, True)
        tgt.data.bones.active = pb.bone

        # seta as props do painel (se configuradas)
        for prop_cfg, value in (
            (AIMSPACE_DISTANCE_PROP, AIMSPACE_DISTANCE),
            (AIMSPACE_AXIS_PROP, AIMSPACE_AXIS),
            (AIMSPACE_WORLD_PROP, AIMSPACE_WORLD_TRANSLATION),
        ):
            if prop_cfg:
                holder_name, attr = prop_cfg
                holder = getattr(context, holder_name, None)
                if holder is not None:
                    try:
                        setattr(holder, attr, value)
                    except Exception:
                        pass

        # acha o operator do aimspace
        op = _resolve_op(AIMSPACE_OP_ID)
        if op is None:
            cands = _find_aimspace_ops()
            self.report({'ERROR'},
                        "Operador '%s' não existe (ative o addon Space Switching). Candidatos: %s"
                        % (AIMSPACE_OP_ID, ", ".join(cands) or "nenhum"))
            return {'CANCELLED'}

        # snapshot dos objetos antes, pra descobrir o empty criado depois
        before = set(o.name for o in bpy.data.objects)

        # roda o aimspace com o default (distancia 1); ajuste fino de posicao
        # vem depois movendo o empty +1.5 no local Y
        try:
            op()
        except Exception as e:
            self.report({'ERROR'}, "Aim Space falhou: %s" % e)
            return {'CANCELLED'}

        # empty(s) novo(s)
        new_empties = [o for o in bpy.data.objects
                       if o.name not in before and o.type == 'EMPTY']
        if not new_empties:
            self.report({'WARNING'}, "Aim Space rodou, mas nenhum empty novo foi achado")
            return {'FINISHED'}

        empty = new_empties[0]

        # seleciona o empty e trima os keyframes (so 1o e ultimo)
        bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.object.select_all(action='DESELECT')
        empty.select_set(True)
        context.view_layer.objects.active = empty

        trim_err = _trim_action_to_ends(empty)

        # move o empty +1.5 no local Y (nos 2 keyframes)
        move_err = None
        if not trim_err:
            move_err = _move_empty_local_y(context, empty, MOVE_EMPTY_LOCAL_Y)

        if trim_err:
            self.report({'WARNING'}, "Empty '%s' criado, mas o corte falhou: %s"
                        % (empty.name, trim_err))
        elif move_err:
            self.report({'WARNING'}, "Empty aparado, mas o movimento falhou: %s" % move_err)
        else:
            self.report({'INFO'},
                        "Aim Space ok + empty '%s' aparado + movido 1.5 no Y local"
                        % empty.name)
        return {'FINISHED'}


# =====================================================================
# Validacao de danca (emote UGC do Roblox)
# ---------------------------------------------------------------------
# Replica as checagens do pacote UGCValidation que vem com o Roblox Studio
# (validationFolders/CurveAnim*):
#   CurveAnimBoundsValid     altura minima e distancia maxima do HumanoidRootPart
#   CurveAnimSpeedBounded    velocidade de cada parte, amostrada a 30 Hz
#   CurveAnimPositionBounded translacao de cada junta (menos LowerTorso)
#   CurveAnimRotationBounded velocidade de rotacao (desligada por padrao la)
#   CurveAnimLengthBounded   duracao maxima
# Os limites sao flags que a Roblox muda sem aviso (a separacao de junta foi
# de 0.3 para 170 studs, a distancia do root de 25 para 7.4). Por isso ficam
# nas preferencias do addon, valem para todos os arquivos, e o botao
# "Buscar limites da Roblox" le os valores do dia.
# =====================================================================
R15_PARENT = {
    "LowerTorso": "HumanoidRootPart",
    "UpperTorso": "LowerTorso",
    "Head": "UpperTorso",
    "LeftUpperArm": "UpperTorso",
    "LeftLowerArm": "LeftUpperArm",
    "LeftHand": "LeftLowerArm",
    "RightUpperArm": "UpperTorso",
    "RightLowerArm": "RightUpperArm",
    "RightHand": "RightLowerArm",
    "LeftUpperLeg": "LowerTorso",
    "LeftLowerLeg": "LeftUpperLeg",
    "LeftFoot": "LeftLowerLeg",
    "RightUpperLeg": "LowerTorso",
    "RightLowerLeg": "RightUpperLeg",
    "RightFoot": "RightLowerLeg",
}
ROOT_BONE = "HumanoidRootPart"
VALIDATION_HZ = 30.0   # taxa fixa em que a Roblox amostra a animacao

# flags publicas do Roblox Studio: e daqui que o validador de la tira os limites
ROBLOX_FLAGS_URL = "https://clientsettingscdn.roblox.com/v2/settings/application/PCStudioApp"
# preferencia -> (flag, valor do codigo da Roblox quando a flag nao vem, fator)
ROBLOX_LIMIT_FLAGS = {
    "lim_max_speed": ("FStringUGCValidationMaxAnimationDeltas", 1.5, VALIDATION_HZ),
    "lim_max_distance": ("FStringUGCValidationMaxAnimationBounds", 25.0, 1.0),
    "lim_min_height": ("FStringUGCValidateAnimationHeightTol", -3.1, 1.0),
    "lim_max_separation": ("FStringUGCValidateMaxAnimationMovement", 0.3, 1.0),
    "lim_max_length": ("FStringUGCValidationMaxAnimationLength", 10.0, 1.0),
}
# o que a Roblox usava em 10/12/2026: vale ate alguem apertar o botao
LIMIT_DEFAULTS = {
    "lim_max_speed": 51.0,
    "lim_max_distance": 7.4,
    "lim_min_height": -3.1,
    "lim_max_separation": 170.0,
    "lim_max_length": 10.0,
}


def _parse_roblox_limits(text):
    """Tira os limites de emote do texto das flags da Roblox (site ou arquivo do
    Studio). Flag que nao vem usa o valor do codigo da Roblox. None se o texto
    nao for uma lista de flags."""
    if not text or "UGCValidat" not in text:
        return None

    def flag(name):
        m = re.search(r'"%s"\s*:\s*"([^"]*)"' % re.escape(name), text)
        if not m:
            return None
        try:
            return float(m.group(1))
        except ValueError:
            return None

    out = {}
    for key, (name, fallback, factor) in ROBLOX_LIMIT_FLAGS.items():
        v = flag(name)
        out[key] = (fallback if v is None else v) * factor
    # a separacao pode ter um valor proprio por parte: vale o mais apertado
    for raw in re.findall(r'"FStringUGCValidateMaxAnimationMovement[A-Z][A-Za-z]+"\s*:\s*"([^"]+)"', text):
        try:
            out["lim_max_separation"] = min(out["lim_max_separation"], float(raw))
        except ValueError:
            pass
    return out


def _limits(context):
    """Limites em uso: os das preferencias do addon; sem addon, os de fabrica."""
    class _L:
        pass
    lim = _L()
    prefs = _prefs(context)
    for key, default in LIMIT_DEFAULTS.items():
        setattr(lim, key[4:], getattr(prefs, key, default) if prefs is not None else default)
    return lim


def _fmt_limit(v):
    return ("%.2f" % v).rstrip("0").rstrip(".")


def _validation_target(context):
    """Armature a validar: o ativo (se for armature), senao o 'armature'."""
    ob = context.object
    if ob is not None and ob.type == 'ARMATURE':
        return ob
    ob = bpy.data.objects.get(TARGET_ARMATURE_NAME)
    if ob is not None and ob.type == 'ARMATURE':
        return ob
    return None


def _validation_range(scene, obj, use_action_range):
    ad = obj.animation_data
    if use_action_range and ad and ad.action:
        a, b = ad.action.frame_range
        return float(a), float(b)
    return float(scene.frame_start), float(scene.frame_end)


def _sample_pose(obj, parts, root_rest, scale):
    """Para o frame ja avaliado devolve {parte: (centro, rotacao, sep)} com
    tudo medido como a Roblox mede: HumanoidRootPart parado na origem.
    centro  = meio do bone (centro da parte), em studs, relativo ao root
    rotacao = quaternion da parte no espaco do root
    sep     = quanto a junta se afastou do pai R15 em relacao ao repouso"""
    pbs = obj.pose.bones
    root_pb = pbs.get(ROOT_BONE)
    if root_pb is not None:
        # desfaz o movimento do root: leva a pose pro espaco em que ele esta
        # exatamente na posicao de repouso
        fix = root_rest @ root_pb.matrix.inverted()
    else:
        fix = mathutils.Matrix.Identity(4)
    origin = root_rest.translation

    out = {}
    for name in parts:
        pb = pbs[name]
        center = fix @ ((pb.head + pb.tail) * 0.5)
        rot = (fix @ pb.matrix).to_quaternion()

        sep = 0.0
        parent = pbs.get(R15_PARENT[name])
        if parent is not None:
            now = (parent.matrix.inverted() @ pb.matrix).translation
            rest = (parent.bone.matrix_local.inverted() @ pb.bone.matrix_local).translation
            sep = (now - rest).length * scale
        out[name] = ((center - origin) * scale, rot, sep)
    return out


def _run_validation(context, obj, st):
    """Varre a animacao a 30 Hz. Devolve lista de dicts (um por checagem) ou
    string de erro."""
    scene = context.scene
    parts = [n for n in R15_PARENT if n in obj.pose.bones]
    if not parts:
        return "Nenhum bone R15 (LowerTorso, UpperTorso, Head...) em '%s'" % obj.name

    fps = scene.render.fps / scene.render.fps_base
    start, end = _validation_range(scene, obj, st.use_action_range)
    if end <= start:
        return "Intervalo de frames vazio"
    duration = (end - start) / fps

    ws = obj.matrix_world.to_scale()
    scale = (abs(ws.x) + abs(ws.y) + abs(ws.z)) / 3.0 * st.studs_per_unit

    root_bone = obj.data.bones.get(ROOT_BONE)
    if root_bone is not None:
        root_rest = root_bone.matrix_local.copy()
    else:
        # sem bone de root: assume o root 3 studs acima da origem do armature
        root_rest = mathutils.Matrix.Translation((0.0, 0.0, 3.0 / scale))

    # frames de amostra: 30 Hz + o ultimo frame (igual ao validador)
    step = fps / VALIDATION_HZ
    frames = []
    f = start
    while f <= end + 1e-6:
        frames.append(f)
        f += step
    if abs(frames[-1] - end) > 1e-4:
        frames.append(end)

    # pior caso de cada checagem: [valor, frame, parte, n_violacoes]
    low = [None, 0.0, "", 0]
    far = [0.0, 0.0, "", 0]
    spd = [0.0, 0.0, "", 0]
    sep = [0.0, 0.0, "", 0]
    rsp = [0.0, 0.0, "", 0]
    bad_bones = set()

    max_step = st.max_speed / VALIDATION_HZ          # studs por amostra
    max_rot_step = st.max_rot_speed / VALIDATION_HZ  # graus por amostra

    saved_frame = scene.frame_current
    saved_sub = scene.frame_subframe
    prev = None
    try:
        for i, fr in enumerate(frames):
            whole = int(math.floor(fr))
            scene.frame_set(whole, subframe=fr - whole)
            cur = _sample_pose(obj, parts, root_rest, scale)
            # a ultima amostra pode ficar a menos de 1/30 s da anterior
            dt_ratio = 1.0
            if prev is not None:
                dt_ratio = max((fr - frames[i - 1]) / step, 1e-6)

            for name in parts:
                pos, rot, s = cur[name]

                h = pos.z
                if low[0] is None or h < low[0]:
                    low[0], low[1], low[2] = h, fr, name
                if h < st.min_height:
                    low[3] += 1
                    bad_bones.add(name)

                d = pos.length
                if d > far[0]:
                    far[0], far[1], far[2] = d, fr, name
                if d > st.max_distance:
                    far[3] += 1
                    bad_bones.add(name)

                if name != "LowerTorso":
                    if s > sep[0]:
                        sep[0], sep[1], sep[2] = s, fr, name
                    if s > st.max_separation:
                        sep[3] += 1
                        bad_bones.add(name)

                if prev is not None:
                    ppos, prot, _ps = prev[name]
                    v = (pos - ppos).length / dt_ratio      # studs por 1/30 s
                    if v > spd[0]:
                        spd[0], spd[1], spd[2] = v, fr, name
                    if v > max_step:
                        spd[3] += 1
                        bad_bones.add(name)

                    a = math.degrees(rot.rotation_difference(prot).angle)
                    if a > 180.0:
                        a = 360.0 - a
                    a /= dt_ratio
                    if a > rsp[0]:
                        rsp[0], rsp[1], rsp[2] = a, fr, name
                    if st.check_rot_speed and a > max_rot_step:
                        rsp[3] += 1
                        bad_bones.add(name)
            prev = cur
    finally:
        scene.frame_set(int(saved_frame), subframe=saved_sub)

    rows = []

    def add(label, text, ok, frame, bone, count, skipped=False):
        rows.append({"label": label, "text": text, "ok": ok, "frame": int(round(frame)),
                     "bone": bone, "count": count, "skipped": skipped})

    add("Duração", "%.2f s  (máx %.1f)" % (duration, st.max_length),
        duration <= st.max_length, end, "", 0 if duration <= st.max_length else 1)
    add("Velocidade", "%.1f studs/s  (máx %s)" % (spd[0] * VALIDATION_HZ, _fmt_limit(st.max_speed)),
        spd[3] == 0, spd[1], spd[2], spd[3])
    add("Distância do root", "%.2f studs  (máx %s)" % (far[0], _fmt_limit(st.max_distance)),
        far[3] == 0, far[1], far[2], far[3])
    add("Altura mínima", "%.2f studs  (mín %.2f)" % (low[0] or 0.0, st.min_height),
        low[3] == 0, low[1], low[2], low[3])
    add("Separação da junta", "%.2f studs  (máx %s)" % (sep[0], _fmt_limit(st.max_separation)),
        sep[3] == 0, sep[1], sep[2], sep[3])
    add("Giro", "%.0f °/s  (máx %.0f)" % (rsp[0] * VALIDATION_HZ, st.max_rot_speed),
        rsp[3] == 0, rsp[1], rsp[2], rsp[3], skipped=not st.check_rot_speed)

    return {"rows": rows, "bones": sorted(bad_bones), "samples": len(frames),
            "start": start, "end": end, "parts": len(parts),
            "has_root": root_bone is not None}


class ARMFLIP_ValRow(bpy.types.PropertyGroup):
    label: bpy.props.StringProperty()
    text: bpy.props.StringProperty()
    ok: bpy.props.BoolProperty()
    skipped: bpy.props.BoolProperty()
    frame: bpy.props.IntProperty()
    bone: bpy.props.StringProperty()
    count: bpy.props.IntProperty()


class ARMFLIP_ValSettings(bpy.types.PropertyGroup):
    studs_per_unit: bpy.props.FloatProperty(
        name="Studs por unidade",
        description="Quantos studs do Roblox vale 1 unidade do Blender neste rig (rig padrão R15 = 1)",
        default=1.0, min=0.0001, soft_max=100.0)
    check_rot_speed: bpy.props.BoolProperty(
        name="Checar velocidade de giro",
        description="Também reprova partes girando rápido demais (a Roblox ainda deixa esta checagem desligada)",
        default=False)
    max_rot_speed: bpy.props.FloatProperty(
        name="Giro máx (°/s)",
        description="Velocidade máxima de rotação de cada parte, em graus por segundo",
        default=1750.0, min=1.0, soft_max=5000.0)
    use_timeline: bpy.props.BoolProperty(
        name="Usar intervalo da timeline",
        description="Ligado: valida do início ao fim da timeline. Desligado: usa o intervalo da action",
        default=True)
    show_limits: bpy.props.BoolProperty(name="Limites", default=False)
    summary: bpy.props.StringProperty(default="")
    passed: bpy.props.BoolProperty(default=False)
    target: bpy.props.StringProperty(default="")


class ARMFLIP_OT_validate(bpy.types.Operator):
    bl_idname = "armflip.validate"
    bl_label = "Validar Dança (Roblox)"
    bl_description = ("Confere a animação com as regras de emote UGC do Roblox: velocidade de cada "
                      "parte, distância e altura em relação ao HumanoidRootPart, separação das "
                      "juntas e duração")
    bl_options = {'REGISTER'}

    @classmethod
    def poll(cls, context):
        return _validation_target(context) is not None

    def execute(self, context):
        scene = context.scene
        st = scene.armflip_val
        obj = _validation_target(context)

        # o painel mostra "usar timeline"; o scan quer saber se usa a action
        class _S:
            pass
        cfg = _S()
        for k in ("studs_per_unit", "check_rot_speed", "max_rot_speed"):
            setattr(cfg, k, getattr(st, k))
        lim = _limits(context)
        for k in ("max_speed", "max_distance", "min_height", "max_separation", "max_length"):
            setattr(cfg, k, getattr(lim, k))
        cfg.use_action_range = not st.use_timeline

        res = _run_validation(context, obj, cfg)
        scene.armflip_val_rows.clear()
        st.target = obj.name
        if isinstance(res, str):
            st.summary = res
            st.passed = False
            self.report({'ERROR'}, res)
            return {'CANCELLED'}

        failed = 0
        for r in res["rows"]:
            it = scene.armflip_val_rows.add()
            it.label, it.text, it.ok = r["label"], r["text"], r["ok"]
            it.frame, it.bone, it.count, it.skipped = r["frame"], r["bone"], r["count"], r["skipped"]
            if not r["ok"] and not r["skipped"]:
                failed += 1

        st.passed = failed == 0
        rng = "frames %d-%d, %d amostras" % (round(res["start"]), round(res["end"]), res["samples"])
        if failed:
            st.summary = "%d checagem(ns) reprovada(s)  [%s]" % (failed, rng)
            self.report({'WARNING'}, "Dança reprovada: %d checagem(ns). Partes: %s"
                        % (failed, ", ".join(res["bones"]) or "-"))
        else:
            st.summary = "Passou em tudo  [%s]" % rng
            self.report({'INFO'}, "Dança válida para o Roblox (%s)" % rng)
        if not res["has_root"]:
            self.report({'WARNING'}, "Sem bone 'HumanoidRootPart': medi a partir de 3 studs acima da origem")

        for w in context.window_manager.windows:
            for a in w.screen.areas:
                if a.type == 'VIEW_3D':
                    a.tag_redraw()
        return {'FINISHED'}


class ARMFLIP_OT_val_goto(bpy.types.Operator):
    bl_idname = "armflip.val_goto"
    bl_label = "Ir para o pior frame"
    bl_description = "Vai para o frame onde esta checagem teve o pior valor e seleciona o bone"

    index: bpy.props.IntProperty()

    def execute(self, context):
        scene = context.scene
        rows = scene.armflip_val_rows
        if not (0 <= self.index < len(rows)):
            return {'CANCELLED'}
        row = rows[self.index]
        scene.frame_set(row.frame)
        obj = bpy.data.objects.get(scene.armflip_val.target)
        if obj is not None and obj.type == 'ARMATURE' and row.bone:
            pb = obj.pose.bones.get(row.bone)
            if pb is not None:
                for b in obj.pose.bones:
                    _select_bone(b, False)
                _select_bone(pb, True)
                obj.data.bones.active = pb.bone
        return {'FINISHED'}


class ARMFLIP_OT_fetch_limits(bpy.types.Operator):
    bl_idname = "armflip.fetch_limits"
    bl_label = "Buscar limites da Roblox"
    bl_description = ("Lê os limites de emote que a Roblox está usando hoje e guarda nas "
                      "preferências. Vale para todos os arquivos. Sem internet, usa o que o "
                      "Roblox Studio deste PC baixou por último")
    bl_options = {'REGISTER'}

    def execute(self, context):
        prefs = _prefs(context)
        if prefs is None:
            self.report({'ERROR'}, "Instale o Flip Tool como addon para guardar os limites")
            return {'CANCELLED'}
        lim, source = None, ""
        if getattr(bpy.app, "online_access", True):
            try:
                lim = _parse_roblox_limits(_http_get(ROBLOX_FLAGS_URL, 25).decode("utf-8", "replace"))
                source = "site da Roblox"
            except Exception:
                lim = None
        if lim is None:
            path = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Roblox", "ClientSettings",
                                "StudioAppSettings.json")
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    lim = _parse_roblox_limits(fh.read())
                source = "Roblox Studio deste PC"
            except OSError:
                lim = None
        if lim is None:
            self.report({'ERROR'}, "Não deu pra ler os limites da Roblox. Confira a internet")
            return {'CANCELLED'}

        changed = [k for k, v in lim.items() if abs(getattr(prefs, k) - v) > 1e-6]
        for k, v in lim.items():
            setattr(prefs, k, v)
        prefs.limites_em = "%s, %s" % (time.strftime("%d/%m/%Y"), source)
        context.preferences.is_dirty = True
        if changed:
            self.report({'WARNING'}, "A Roblox mudou %d limite(s). Valide a dança de novo" % len(changed))
        else:
            self.report({'INFO'}, "Limites conferidos: iguais aos da Roblox")
        _redraw_panels()
        return {'FINISHED'}


def _draw_validation(layout, context):
    scene = context.scene
    st = scene.armflip_val
    box = layout.box()
    box.label(text="Validação Roblox (emote UGC)", icon='CHECKMARK')

    obj = _validation_target(context)
    if obj is None:
        box.label(text="Selecione um armature", icon='ERROR')
    else:
        box.label(text=obj.name, icon='ARMATURE_DATA')

    row = box.row()
    row.scale_y = 1.4
    row.operator(ARMFLIP_OT_validate.bl_idname, icon='PLAY')

    head = box.row()
    head.prop(st, "show_limits", icon='TRIA_DOWN' if st.show_limits else 'TRIA_RIGHT',
              emboss=False)
    if st.show_limits:
        col = box.column(align=True)
        prefs = _prefs(context)
        if prefs is not None:
            col.prop(prefs, "lim_max_speed")
            col.prop(prefs, "lim_max_distance")
            col.prop(prefs, "lim_min_height")
            col.prop(prefs, "lim_max_separation")
            col.prop(prefs, "lim_max_length")
            col.operator(ARMFLIP_OT_fetch_limits.bl_idname, icon='URL')
            col.label(text="Lidos da Roblox em %s" % prefs.limites_em if prefs.limites_em
                      else "Valores da Roblox em 10/12/2026", icon='INFO')
            col.separator()
        col.prop(st, "studs_per_unit")
        col.prop(st, "use_timeline")
        col.prop(st, "check_rot_speed")
        sub = col.row()
        sub.enabled = st.check_rot_speed
        sub.prop(st, "max_rot_speed")

    if not st.summary:
        return
    res = box.column(align=True)
    top = res.row()
    top.alert = not st.passed
    top.label(text=st.summary, icon='CHECKMARK' if st.passed else 'ERROR')
    for i, r in enumerate(scene.armflip_val_rows):
        line = res.row(align=True)
        if r.skipped:
            icon = 'RADIOBUT_OFF'
        else:
            icon = 'CHECKMARK' if r.ok else 'CANCEL'
            line.alert = not r.ok
        txt = "%s: %s" % (r.label, r.text)
        if r.bone:
            txt += "  ·  %s" % r.bone
        if r.count and not r.skipped and r.label != "Duração":
            txt += "  ·  x%d" % r.count
        line.label(text=txt, icon=icon)
        if r.bone:
            op = line.operator(ARMFLIP_OT_val_goto.bl_idname, text="", icon='VIEWZOOM')
            op.index = i


# =====================================================================
# Cotovelo so no X (dobradica)
# ---------------------------------------------------------------------
# Animacao retargetada costuma vir com o antebraco girando em X, Y e Z.
# Aqui o antebraco passa a girar SO no X local (o eixo vermelho), sem
# mudar a pose: o que sobrava de giro vira torcao do braco de cima (em
# volta do proprio comprimento) e rotacao da mao.
# =====================================================================
ELBOW_SIDES = ("Left", "Right")
# quando o pulso original fica fora do alcance do braco, a junta do ombro pode
# ceder ate isto (studs) na direcao do pulso. Fica abaixo do limite de 0.3 da
# Roblox para separacao de junta.
ELBOW_SHOULDER_SLACK = 0.2


def _bone_key_frames(fcurves, bone_name):
    """Frames (float) em que o bone tem keyframe de rotacao."""
    prefix = 'pose.bones["%s"].rotation' % bone_name
    frames = set()
    for fc in fcurves:
        if fc.data_path.startswith(prefix):
            for kp in fc.keyframe_points:
                frames.add(round(kp.co.x, 4))
    return sorted(frames)


def _find_elbow_chain(obj, fcurves, side):
    """(upper, lower, hand) pose bones do lado, ou None. O 'lower' e o bone
    de antebraco que realmente tem a animacao (ex: LeftLowerArm.001)."""
    base = side + "LowerArm"
    cands = [pb for pb in obj.pose.bones
             if pb.name == base or pb.name.startswith(base + ".")]
    best, best_n = None, 1   # precisa de 2+ frames keyados
    for pb in cands:
        n = len(_bone_key_frames(fcurves, pb.name))
        if n > best_n:
            best, best_n = pb, n
    if best is None or best.parent is None:
        return None
    hand = None
    for ch in best.children:
        if ch.name.startswith(side + "Hand"):
            # prefere o controle (.001) ao bone de deform
            if hand is None or "." in ch.name:
                hand = ch
    return best.parent, best, hand


def _rotation_locked(pb):
    """Bone com a rotacao toda travada (ex: bone de configuracao do rig que
    so guarda propriedades tipo 'IK ON/OFF'): nunca deve receber keyframe."""
    return all(pb.lock_rotation)


def _arm_driver_bone(upper):
    """Bone que de fato gira o braco. Se o pai do antebraco tem a rotacao
    travada (bone de configuracao), sobe ate o primeiro pai com rotacao livre
    (ex: RightShoulder). Devolve None se nao achar nenhum."""
    pb = upper
    while pb is not None and _rotation_locked(pb):
        pb = pb.parent
    return pb


def _set_bone_rotation(pb, quat, frame):
    """Aplica 'quat' no bone respeitando o rotation_mode e insere keyframe."""
    if pb.rotation_mode == 'QUATERNION':
        pb.rotation_quaternion = quat
        pb.keyframe_insert("rotation_quaternion", frame=frame)
    elif pb.rotation_mode == 'AXIS_ANGLE':
        axis, angle = quat.to_axis_angle()
        pb.rotation_axis_angle = (angle, axis.x, axis.y, axis.z)
        pb.keyframe_insert("rotation_axis_angle", frame=frame)
    else:
        pb.rotation_euler = quat.to_euler(pb.rotation_mode)
        pb.keyframe_insert("rotation_euler", frame=frame)


def _reset_hand_rotation(fcurves, lower, side, first, last):
    """Poe a mao (e os bones de mao abaixo do antebraco) na pose padrao:
    apaga as curvas de rotacao e deixa rotacao zero keyada no primeiro e no
    ultimo frame. Devolve os nomes dos bones resetados."""
    names = []
    todo = [ch for ch in lower.children if ch.name.startswith(side + "Hand")]
    while todo:
        pb = todo.pop()
        names.append(pb.name)
        todo.extend(ch for ch in pb.children if ch.name.startswith(side + "Hand"))

        prefix = 'pose.bones["%s"].rotation' % pb.name
        for fc in [fc for fc in fcurves if fc.data_path.startswith(prefix)]:
            fcurves.remove(fc)
        ident = mathutils.Quaternion((1.0, 0.0, 0.0, 0.0))
        for fr in (first, last):
            _set_bone_rotation(pb, ident, fr)
    return names


def _rot_x_vec(v, theta):
    """Gira o vetor v em volta do X por theta."""
    c, sn = math.cos(theta), math.sin(theta)
    return mathutils.Vector((v.x, v.y * c - v.z * sn, v.y * sn + v.z * c))


def _lock_elbows_x(context, obj, hand_mode='REST'):
    """Deixa os antebracos girando so no X local, mantendo o pulso e a mao
    onde estavam. Funciona como um IK de 2 ossos:
      - o braco de cima gira em volta da junta do ombro do R15 (sem transladar
        em relacao ao UpperTorso, que e o que a Roblox exige);
      - o cotovelo dobra so no X o quanto precisa pra alcancar o pulso;
      - a sobra de liberdade (giro em volta da linha ombro-pulso) e usada pra
        deixar o cotovelo o mais perto possivel de onde estava.
    Devolve dict de resultado ou string de erro."""
    fcurves = _fcurves(obj)
    if fcurves is None:
        return "'%s' sem animação (action)" % obj.name

    chains = []
    for side in ELBOW_SIDES:
        ch = _find_elbow_chain(obj, fcurves, side)
        if ch is not None:
            chains.append((side,) + ch)
    if not chains:
        return "Nenhum LowerArm com animação em '%s'" % obj.name

    scene = context.scene
    saved_frame, saved_sub = scene.frame_current, scene.frame_subframe
    report = []
    torso = obj.pose.bones.get("UpperTorso")

    try:
        for side, upper, lower, hand in chains:
            frames = _bone_key_frames(fcurves, lower.name)
            # quem recebe os keyframes do braco: o proprio 'upper' ou, se ele
            # for um bone de configuracao travado, o primeiro pai livre
            driver = _arm_driver_bone(upper)
            if driver is None:
                report.append("%s: braço de cima '%s' tem rotação travada e nenhum pai livre; pulei"
                              % (lower.name, upper.name))
                continue
            u_rest = upper.bone.matrix_local
            l_rest = lower.bone.matrix_local

            # junta do ombro do R15 = cabeca do bone de deform "<Lado>UpperArm"
            joint = obj.pose.bones.get(side + "UpperArm")
            if joint is None or joint == upper:
                s_rest = u_rest.translation.copy()
            else:
                s_rest = joint.bone.matrix_local.translation.copy()

            # quadro do braco: orientacao do bone de cima, origem na junta
            f_rest = u_rest.copy()
            f_rest.translation = s_rest
            f_to_u = f_rest.inverted() @ u_rest
            e_loc = f_rest.inverted() @ l_rest.translation      # cotovelo no quadro do braco
            c = (u_rest.to_3x3().inverted() @ l_rest.to_3x3())
            c.normalize()
            if hand is not None:
                w_loc = l_rest.inverted() @ hand.bone.matrix_local.translation
            else:
                w_loc = mathutils.Vector((0.0, lower.bone.length, 0.0))
            m = c.transposed() @ e_loc
            ka = m.y * w_loc.y + m.z * w_loc.z
            kb = m.z * w_loc.y - m.y * w_loc.z
            khyp = math.hypot(ka, kb)
            theta0 = math.atan2(kb, ka)
            kconst = e_loc.length_squared + w_loc.length_squared + 2.0 * m.x * w_loc.x

            parent = upper.parent
            p_rest_inv_u = (parent.bone.matrix_local.inverted() @ u_rest) if parent else u_rest.copy()
            torso_to_s = None
            if torso is not None:
                torso_to_s = torso.bone.matrix_local.inverted() @ s_rest

            # 1) le a pose original em todos os frames
            samples = []
            for fr in frames:
                whole = int(math.floor(fr))
                scene.frame_set(whole, subframe=fr - whole)
                lm = lower.matrix.copy()
                if hand is not None:
                    hm = hand.matrix.copy()
                    wrist = hm.translation.copy()
                else:
                    hm = None
                    wrist = lm @ w_loc
                if torso_to_s is not None:
                    s_now = torso.matrix @ torso_to_s
                elif joint is not None:
                    s_now = joint.matrix.translation.copy()
                else:
                    s_now = upper.matrix.translation.copy()
                q = lower.matrix_basis.to_quaternion()
                bend = 2.0 * math.atan2(q.x, q.w)
                if bend > math.pi:
                    bend -= 2.0 * math.pi
                elif bend < -math.pi:
                    bend += 2.0 * math.pi
                samples.append({
                    "frame": fr, "s": s_now, "wrist": wrist, "elbow": lm.translation.copy(),
                    "urot": upper.matrix.to_3x3().normalized(), "hm": hm, "bend": bend,
                    "pm": parent.matrix.copy() if parent else mathutils.Matrix.Identity(4),
                    "off": math.degrees(2.0 * math.atan2(math.hypot(q.y, q.z),
                                                         math.hypot(q.w, q.x))),
                })

            # 2) dobra do cotovelo (so X) que alcanca o pulso. Duas solucoes
            #    (dobrar pra um lado ou pro outro): fica a mais parecida com a
            #    animacao original, a mesma em todos os frames
            # alcance minimo e maximo do pulso a partir da junta
            reach_max = math.sqrt(max(kconst + 2.0 * khyp, 0.0))
            reach_min = math.sqrt(max(kconst - 2.0 * khyp, 0.0))
            alphas = []
            for sm in samples:
                to_wrist = sm["wrist"] - sm["s"]
                dist = to_wrist.length
                # fora do alcance: a junta cede um pouco em direcao ao pulso
                # (ou pra longe dele, se o pulso esta perto demais)
                if dist > reach_max and dist > 1e-8:
                    sm["s"] = sm["s"] + to_wrist / dist * min(dist - reach_max, ELBOW_SHOULDER_SLACK)
                elif dist < reach_min and dist > 1e-8:
                    sm["s"] = sm["s"] - to_wrist / dist * min(reach_min - dist, ELBOW_SHOULDER_SLACK)
                dist2 = (sm["wrist"] - sm["s"]).length_squared
                k = (dist2 - kconst) / 2.0
                r = k / khyp if khyp > 1e-8 else 1.0
                sm["reach"] = abs(r) <= 1.0 + 1e-6
                alphas.append(math.acos(max(-1.0, min(1.0, r))))

            def cost(sign):
                tot = 0.0
                for sm, al in zip(samples, alphas):
                    dlt = (theta0 + sign * al - sm["bend"] + math.pi) % (2.0 * math.pi) - math.pi
                    tot += abs(dlt)
                return tot
            sign = 1.0 if cost(1.0) <= cost(-1.0) else -1.0

            prev_uq = None
            prev_hq = None
            max_off = 0.0
            max_elbow = 0.0
            max_wrist = 0.0
            unreachable = 0
            for sm, al in zip(samples, alphas):
                fr = sm["frame"]
                theta = theta0 + sign * al
                wf = e_loc + c @ _rot_x_vec(w_loc, theta)       # pulso no quadro do braco
                target = sm["wrist"] - sm["s"]

                # a) parte da orientacao original e alinha o pulso com o alvo
                rot = sm["urot"].copy()
                cur = rot @ wf
                if cur.length > 1e-8 and target.length > 1e-8:
                    rot = cur.rotation_difference(target).to_matrix() @ rot
                    # b) gira em volta da linha ombro-pulso pra aproximar o cotovelo
                    axis = target.normalized()
                    e_new = rot @ e_loc
                    e_old = sm["elbow"] - sm["s"]
                    pa = e_new - axis * e_new.dot(axis)
                    pb_ = e_old - axis * e_old.dot(axis)
                    if pa.length > 1e-5 and pb_.length > 1e-5:
                        psi = math.atan2(axis.dot(pa.cross(pb_)), pa.dot(pb_))
                        rot = mathutils.Matrix.Rotation(psi, 3, axis) @ rot

                f_pose = rot.to_4x4()
                f_pose.translation = sm["s"]
                u_pose = f_pose @ f_to_u

                # volta pro frame pra que os pais estejam avaliados; setar
                # pb.matrix deixa o Blender converter a pose pros canais do
                # bone respeitando heranca, constraints do pai etc.
                whole = int(math.floor(fr))
                scene.frame_set(whole, subframe=fr - whole)

                if driver is upper:
                    d_pose = u_pose
                else:
                    # o bone travado fica como esta; gira o pai livre de modo
                    # que o braco de cima chegue em u_pose
                    offset = driver.matrix.inverted() @ upper.matrix
                    d_pose = u_pose @ offset.inverted()
                keep_scale = driver.scale.copy()
                keep_loc = driver.location.copy()
                driver.matrix = d_pose
                driver.scale = keep_scale
                uq = driver.matrix_basis.to_quaternion()
                if prev_uq is not None and uq.dot(prev_uq) < 0.0:
                    uq.negate()
                prev_uq = uq.copy()
                _set_bone_rotation(driver, uq, fr)
                if driver.bone.use_connect:
                    driver.location = (0.0, 0.0, 0.0)
                elif all(driver.lock_location):
                    driver.location = keep_loc
                else:
                    driver.keyframe_insert("location", frame=fr)

                bend_m = mathutils.Matrix.Rotation(theta, 4, 'X')
                _set_bone_rotation(lower, bend_m.to_quaternion(), fr)
                context.view_layer.update()
                l_pose = lower.matrix.copy()

                if hand_mode == 'KEEP' and hand is not None:
                    keep_loc = hand.location.copy()
                    keep_scale = hand.scale.copy()
                    hand.matrix = sm["hm"]
                    hand.location = keep_loc
                    hand.scale = keep_scale
                    hq = hand.matrix_basis.to_quaternion()
                    if prev_hq is not None and hq.dot(prev_hq) < 0.0:
                        hq.negate()
                    prev_hq = hq.copy()
                    _set_bone_rotation(hand, hq, fr)

                max_off = max(max_off, sm["off"])
                max_elbow = max(max_elbow, (l_pose.translation - sm["elbow"]).length)
                max_wrist = max(max_wrist, ((l_pose @ w_loc) - sm["wrist"]).length)
                if not sm["reach"]:
                    unreachable += 1

            txt = ("%s: %d frames, tirei até %.0f° fora do X; cotovelo mudou até %.2f, pulso até %.3f"
                   % (lower.name, len(samples), max_off, max_elbow, max_wrist))
            if driver is not upper:
                txt += "; braço girado por %s (%s é travado, ficou sem key)" % (driver.name, upper.name)
            if hand_mode == 'REST' and frames:
                reset = _reset_hand_rotation(fcurves, lower, side, frames[0], frames[-1])
                if reset:
                    txt += "; mão na pose padrão"
            if unreachable:
                txt += " (%d frames com o braço esticado no limite)" % unreachable
            report.append(txt)
    finally:
        scene.frame_set(int(saved_frame), subframe=saved_sub)

    for fc in fcurves:
        fc.update()
    return {"report": report, "chains": [(u.name, l.name, h.name if h else "") for _s, u, l, h in chains]}


class ARMFLIP_OT_elbow_x(bpy.types.Operator):
    bl_idname = "armflip.elbow_x"
    bl_label = "Cotovelo só no X"
    bl_description = ("Faz os dois LowerArm girarem só no eixo X (o vermelho, a dobra do cotovelo) "
                      "mantendo o pulso no lugar, e deixa as mãos na pose padrão (retas, sem rotação)")
    bl_options = {'REGISTER', 'UNDO'}

    hand_mode: bpy.props.EnumProperty(
        name="Mão",
        description="O que fazer com a rotação das mãos",
        items=[
            ('REST', "Pose padrão", "Zera a rotação das mãos: elas ficam retas, alinhadas com o antebraço"),
            ('KEEP', "Manter direção", "Gira a mão para ela continuar apontando para onde apontava antes"),
            ('NONE', "Não mexer", "Deixa as curvas da mão como estão"),
        ],
        default='REST')

    @classmethod
    def poll(cls, context):
        return _validation_target(context) is not None

    def execute(self, context):
        obj = _validation_target(context)
        ts = context.scene.tool_settings
        autokey = ts.use_keyframe_insert_auto
        ts.use_keyframe_insert_auto = False
        try:
            res = _lock_elbows_x(context, obj, self.hand_mode)
        finally:
            ts.use_keyframe_insert_auto = autokey
        if isinstance(res, str):
            self.report({'ERROR'}, res)
            return {'CANCELLED'}
        self.report({'INFO'}, "Cotovelo só no X  |  " + "  |  ".join(res["report"]))
        return {'FINISHED'}


class ARMFLIP_PT_panel(bpy.types.Panel):
    bl_label = "Flip Tool"
    bl_idname = "ARMFLIP_PT_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Flip Tool"

    def draw(self, context):
        layout = self.layout
        layout.operator(ARMFLIP_OT_flip_reset.bl_idname, icon='ARMATURE_DATA')
        layout.separator()
        layout.operator(ARMFLIP_OT_aimspace.bl_idname, icon='EMPTY_ARROWS')
        layout.separator()
        layout.operator(ARMFLIP_OT_elbow_x.bl_idname, icon='CON_ROTLIMIT')
        layout.separator()
        layout.operator(ARMFLIP_OT_delete_source.bl_idname, icon='TRASH')
        layout.separator()
        _draw_validation(layout, context)
        layout.separator()
        _draw_delivery(layout, context)
        layout.separator()
        _draw_update(layout)


# ---------------------------------------------------------------------------
# Atualizacao pelo GitHub
# Publicar versao nova: subir a versao no bl_info, criar um Release no GitHub
# com a tag "vX.Y.Z" e anexar o arquivo armature_flip_reset.py. Todo mundo que
# tem o plugin ve o aviso no painel e atualiza com 1 clique.
# ---------------------------------------------------------------------------
import os
import json
import threading
import urllib.request

UPDATE_REPO = "flobodo/flip-tool-blender"
UPDATE_ASSET = "armature_flip_reset.py"
# FLIPTOOL_UPDATE_API troca o servidor (usado nos testes com servidor local)
UPDATE_API = os.environ.get("FLIPTOOL_UPDATE_API", "https://api.github.com")

_upd = {"state": "IDLE", "latest": "", "url": "", "msg": "", "notes": ""}


def _ver_tuple(text):
    """'v1.4.2' / '1.4.2' -> (1, 4, 2); None se nao der."""
    text = str(text).strip().lstrip("vV").split("-")[0]
    try:
        return tuple(int(p) for p in text.split("."))
    except ValueError:
        return None


def _current_version():
    return tuple(bl_info["version"])


def _http_get(url, timeout):
    req = urllib.request.Request(url, headers={
        "User-Agent": "FlipTool-Blender-Updater",
        "Accept": "application/vnd.github+json",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _redraw_panels():
    wm = getattr(bpy.context, "window_manager", None)
    if wm is None:
        return
    for win in wm.windows:
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def _watch_state():
    """Timer: redesenha o painel enquanto a thread trabalha."""
    _redraw_panels()
    if _upd["state"] in {"CHECKING", "DOWNLOADING"}:
        return 0.3
    return None


def _check_thread():
    try:
        data = json.loads(_http_get("%s/repos/%s/releases/latest" % (UPDATE_API, UPDATE_REPO), 8))
        tag = data.get("tag_name", "")
        latest = _ver_tuple(tag)
        url = ""
        for asset in data.get("assets", []):
            if asset.get("name") == UPDATE_ASSET:
                url = asset.get("browser_download_url", "")
        if latest is None or not url:
            _upd.update(state="ERROR", msg="Release '%s' sem o arquivo %s" % (tag, UPDATE_ASSET))
        elif latest > _current_version():
            _upd.update(state="AVAILABLE", latest=".".join(map(str, latest)), url=url, msg="",
                        notes=(data.get("name") or "").strip())
        else:
            _upd.update(state="UPTODATE", latest=".".join(map(str, latest)))
    except Exception as e:  # sem internet, repo fora do ar etc.
        _upd.update(state="ERROR", msg="Não deu pra checar: %s" % e)


def _start_check():
    if _upd["state"] in {"CHECKING", "DOWNLOADING", "DONE"}:
        return
    _upd.update(state="CHECKING", msg="")
    threading.Thread(target=_check_thread, daemon=True).start()
    if not bpy.app.timers.is_registered(_watch_state):
        bpy.app.timers.register(_watch_state, first_interval=0.3)


def _validate_download(raw, expected):
    """Confere que o arquivo baixado e mesmo o plugin, inteiro, na versao certa."""
    import ast
    src = raw.decode("utf-8")
    tree = ast.parse(src)
    version = None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "bl_info" for t in node.targets):
            info = ast.literal_eval(node.value)
            version = tuple(info.get("version", ()))
    if version is None:
        raise ValueError("arquivo baixado não tem bl_info")
    if version != expected:
        raise ValueError("versão no arquivo (%s) diferente do release (%s)"
                         % (".".join(map(str, version)), ".".join(map(str, expected))))
    names = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    if not {"register", "unregister"} <= names:
        raise ValueError("arquivo baixado incompleto")
    return src


def _install_thread():
    try:
        raw = _http_get(_upd["url"], 30)
        src = _validate_download(raw, _ver_tuple(_upd["latest"]))
        path = os.path.abspath(__file__)
        tmp = path + ".novo"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(src)
        # guarda a versao atual como .bak antes de trocar
        backup = path + ".bak"
        if os.path.exists(backup):
            os.remove(backup)
        os.replace(path, backup)
        os.replace(tmp, path)
        _upd.update(state="DONE", msg="")
    except Exception as e:
        _upd.update(state="ERROR", msg="Falhou ao atualizar: %s" % e)


def _reload_self():
    """Recarrega o plugin do disco (depois que o operador terminou)."""
    import addon_utils
    name = __name__
    addon_utils.disable(name, default_set=False)
    addon_utils.enable(name, default_set=False)
    _redraw_panels()
    return None


def _startup_check():
    # respeita "Allow Online Access" das Preferences (Blender 4.2+)
    if getattr(bpy.app, "online_access", True):
        _start_check()
    return None


class ARMFLIP_OT_update_check(bpy.types.Operator):
    bl_idname = "armflip.update_check"
    bl_label = "Procurar atualização"
    bl_description = "Procura uma versão nova do Flip Tool no GitHub"

    def execute(self, context):
        if _upd["state"] in {"ERROR", "UPTODATE", "AVAILABLE"}:
            _upd["state"] = "IDLE"
        _start_check()
        return {'FINISHED'}


class ARMFLIP_OT_update_install(bpy.types.Operator):
    bl_idname = "armflip.update_install"
    bl_label = "Atualizar agora"
    bl_description = "Baixa a versão nova do GitHub, troca o arquivo do plugin e recarrega"

    @classmethod
    def poll(cls, context):
        return _upd["state"] == "AVAILABLE"

    def execute(self, context):
        _upd.update(state="DOWNLOADING", msg="")
        threading.Thread(target=_install_thread, daemon=True).start()
        bpy.app.timers.register(_watch_state, first_interval=0.3)
        return {'FINISHED'}


class ARMFLIP_OT_update_reload(bpy.types.Operator):
    bl_idname = "armflip.update_reload"
    bl_label = "Recarregar plugin"
    bl_description = "Carrega a versão nova sem reiniciar o Blender"

    def execute(self, context):
        bpy.app.timers.register(_reload_self, first_interval=0.1)
        return {'FINISHED'}


def _draw_update(layout):
    st = _upd["state"]
    cur = ".".join(map(str, _current_version()))
    if st == "AVAILABLE":
        box = layout.box()
        box.alert = True
        box.label(text="Versão nova: %s (você tem %s)" % (_upd["latest"], cur), icon='ERROR')
        if _upd["notes"]:
            box.label(text=_upd["notes"])
        box.operator(ARMFLIP_OT_update_install.bl_idname, icon='IMPORT')
    elif st == "DOWNLOADING":
        layout.box().label(text="Baixando %s..." % _upd["latest"], icon='SORTTIME')
    elif st == "DONE":
        box = layout.box()
        box.label(text="Atualizado para %s" % _upd["latest"], icon='CHECKMARK')
        box.operator(ARMFLIP_OT_update_reload.bl_idname, icon='FILE_REFRESH')
    else:
        row = layout.row(align=True)
        if st == "CHECKING":
            row.label(text="v%s  procurando..." % cur)
        elif st == "UPTODATE":
            row.label(text="v%s  (última versão)" % cur, icon='CHECKMARK')
        elif st == "ERROR":
            row.label(text="v%s" % cur, icon='ERROR')
        else:
            row.label(text="v%s" % cur)
        row.operator(ARMFLIP_OT_update_check.bl_idname, text="", icon='FILE_REFRESH')
        if st == "ERROR" and _upd["msg"]:
            layout.label(text=_upd["msg"][:90])


# ---------------------------------------------------------------------------
# Entrega: bake do RBX Animations -> servidor de entregas do dono
# O plugin so ENVIA: manda o bake (o mesmo texto que o botao Bake poe no
# clipboard) com o nome da danca e de quem entregou. Quem envia nao precisa de
# conta, token nem configuracao. O servidor guarda cada danca no repositorio
# privado, em dancas/<quem entregou>/<nome da danca>.json; reenviar com o mesmo
# nome troca a que esta la (a antiga fica no historico). Antes de reenviar o painel
# avisa que a danca ja foi enviada e pede confirmacao.
# O endereco do servidor fica no arquivo entrega.json do repositorio do plugin,
# pra poder mudar sem lancar versao nova.
# ---------------------------------------------------------------------------
import re
import time
import zlib
import base64
import urllib.error
import urllib.parse

DELIVERY_FORMAT = "fliptool-entrega/1"
DELIVERY_CONFIG_URL = "https://raw.githubusercontent.com/%s/main/entrega.json" % UPDATE_REPO
# FLIPTOOL_DELIVERY_URL aponta direto pro servidor (usado nos testes com servidor local)
DELIVERY_URL_ENV = os.environ.get("FLIPTOOL_DELIVERY_URL", "")
RBX_ADDON = "roblox_animations_importer_exporter"

_dlv = {"state": "IDLE", "msg": ""}


def _mark_prefs_dirty(self, context):
    # sem isto o Blender nao salva sozinho o que foi digitado no painel
    context.preferences.is_dirty = True


class ARMFLIP_Prefs(bpy.types.AddonPreferences):
    bl_idname = __name__

    entregador: bpy.props.StringProperty(
        name="Seu nome",
        description="Quem está entregando a dança. Vai junto no arquivo, só para catalogar",
        default="", update=_mark_prefs_dirty)
    endereco: bpy.props.StringProperty(
        name="Endereço de entrega",
        description="Deixe vazio: o plugin descobre sozinho. Só preencha se o dono pedir",
        default="", update=_mark_prefs_dirty)

    # limites da validacao de emote: valem para todos os arquivos
    lim_max_speed: bpy.props.FloatProperty(
        name="Velocidade máx (studs/s)",
        description="Velocidade máxima de cada parte em relação ao HumanoidRootPart. "
                    "Flag da Roblox: UGCValidationMaxAnimationDeltas (studs por 1/30 s) x 30",
        default=LIMIT_DEFAULTS["lim_max_speed"], min=0.1, soft_max=120.0, update=_mark_prefs_dirty)
    lim_max_distance: bpy.props.FloatProperty(
        name="Distância máx do root",
        description="Distância máxima do centro de cada parte até o HumanoidRootPart, em studs. "
                    "Flag da Roblox: UGCValidationMaxAnimationBounds",
        default=LIMIT_DEFAULTS["lim_max_distance"], min=0.1, soft_max=100.0, update=_mark_prefs_dirty)
    lim_min_height: bpy.props.FloatProperty(
        name="Altura mínima",
        description="Altura mais baixa que o centro de uma parte pode ficar em relação ao "
                    "HumanoidRootPart, em studs (o chão fica em -3.0). "
                    "Flag da Roblox: UGCValidateAnimationHeightTol",
        default=LIMIT_DEFAULTS["lim_min_height"], soft_min=-10.0, max=0.0, update=_mark_prefs_dirty)
    lim_max_separation: bpy.props.FloatProperty(
        name="Separação máx da junta",
        description="Quanto a junta de uma parte (menos o LowerTorso) pode sair do lugar, em studs. "
                    "Flag da Roblox: UGCValidateMaxAnimationMovement. Era 0.3; hoje a Roblox usa "
                    "170, ou seja, na prática não reprova",
        default=LIMIT_DEFAULTS["lim_max_separation"], min=0.0, soft_max=200.0, update=_mark_prefs_dirty)
    lim_max_length: bpy.props.FloatProperty(
        name="Duração máx (s)",
        description="Duração máxima do emote em segundos. "
                    "Flag da Roblox: UGCValidationMaxAnimationLength",
        default=LIMIT_DEFAULTS["lim_max_length"], min=0.1, soft_max=60.0, update=_mark_prefs_dirty)
    limites_em: bpy.props.StringProperty(default="")

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "entregador")
        col.prop(self, "endereco")
        col.separator()
        col.label(text="Limites da validação de emote (Roblox)")
        for key in LIMIT_DEFAULTS:
            col.prop(self, key)
        col.operator("armflip.fetch_limits", icon='URL')


class ARMFLIP_Delivery(bpy.types.PropertyGroup):
    dance_name: bpy.props.StringProperty(
        name="Dança",
        description="Nome da dança. Vazio: usa o nome do arquivo .blend")


def _prefs(context):
    addon = context.preferences.addons.get(__name__)
    return addon.preferences if addon else None


def _safe_name(text):
    """Nome que serve de arquivo e de pasta no repositorio."""
    text = re.sub(r'[<>:"/\\|?*#%\x00-\x1f]', "_", str(text))
    return re.sub(r"\s+", " ", text).strip().strip(".")[:80]


def _find_armature(context, name):
    """Armature pelo nome: primeiro na cena, depois em bpy.data (inclui linkado)."""
    if not name:
        return None
    scene_objs = getattr(context.scene, "objects", None)
    ob = scene_objs.get(name) if scene_objs is not None else None
    if ob is None:
        ob = bpy.data.objects.get(name)
    if ob is None:
        ob = next((o for o in bpy.data.objects if o.name == name), None)
    return ob if ob is not None and ob.type == 'ARMATURE' else None


def _is_r15_rig(ob):
    return ob is not None and ob.type == 'ARMATURE' and any(n in ob.pose.bones for n in R15_PARENT)


def _rbx_rig(context):
    """Rig que vai no bake. Devolve (objeto, origem, motivo).
    origem: 'painel' (escolhido no RBX Animations) ou 'auto' (achado pelo Flip Tool).
    motivo: por que o painel não deu um rig (vazio se deu)."""
    scene = context.scene
    # 2.x/3.x: scene.rbx_anim_settings.rbx_anim_armature
    # 1.x (antigo): scene.rbx_anim_armature direto na cena
    # bem antigo (Rbx Animations de arquivo único): sem escolha, sempre o objeto "__Rig"
    settings = getattr(scene, "rbx_anim_settings", None)
    holder = settings if settings is not None else \
        (scene if hasattr(scene, "rbx_anim_armature") else None)
    if holder is not None:
        try:
            name = holder.rbx_anim_armature
        except Exception:
            name = ""
        ob = _find_armature(context, name)
        if ob is not None:
            return ob, "painel", ""
        motivo = ("o rig '%s' do painel não existe mais" % name) if name else \
            "o campo de rig do RBX Animations está vazio"
    elif hasattr(bpy.types, "OBJECT_OT_rbxanims_bake"):
        ob = _find_armature(context, "__Rig")
        if ob is not None:
            return ob, "painel", ""
        motivo = "RBX Animations antigo sem rig '__Rig'"
    else:
        motivo = "o RBX Animations não está ativo neste Blender"
    # Plano B: o enum do RBX Animations guarda a posição na lista, não o nome; se um
    # armature foi apagado ou importado depois da escolha, a leitura volta vazia mesmo com
    # o painel parecendo certo. Usa o armature ativo; senão o único rig R15 da cena.
    ob = context.object
    if _is_r15_rig(ob):
        return ob, "auto", motivo
    rigs = [o for o in context.scene.objects if _is_r15_rig(o)]
    if len(rigs) == 1:
        return rigs[0], "auto", motivo
    ob = _find_armature(context, TARGET_ARMATURE_NAME)
    if _is_r15_rig(ob):
        return ob, "auto", motivo
    return None, "", motivo


def _rbx_armature(context):
    """Rig escolhido no painel do RBX Animations (ou achado pelo plano B)."""
    return _rbx_rig(context)[0]


def _action_name(ob):
    ad = ob.animation_data if ob is not None else None
    return ad.action.name if ad and ad.action else ""


def _default_dance_name(context):
    """Nome da dança quando o campo fica vazio: o nome do arquivo .blend, que é onde
    o animador sempre põe o nome da dança. Arquivo ainda não salvo: nome da action."""
    path = bpy.data.filepath
    name = _safe_name(os.path.splitext(os.path.basename(path))[0]) if path else ""
    if name:
        return name
    for ob in (_rbx_armature(context), _validation_target(context)):
        name = _safe_name(_action_name(ob))
        if name:
            return name
    return ""


def _rbx_module():
    """Modulo do RBX Animations que tem o serialize (a base do botao Bake)."""
    import sys
    import importlib
    for name in list(sys.modules):
        if name == RBX_ADDON or name.endswith("." + RBX_ADDON):
            try:
                return importlib.import_module(name + ".operators.animation_ops")
            except Exception:
                return None
    return None


def _bake(context):
    """Faz o mesmo bake do botao do RBX Animations.
    Devolve (texto_base64, info) ou (None, mensagem de erro)."""
    ao, origem, motivo = _rbx_rig(context)
    mod = _rbx_module()
    if mod is None and not hasattr(bpy.types, "OBJECT_OT_rbxanims_bake"):
        return None, "Addon RBX Animations (Roblox Animations) não está ativo"
    if ao is None:
        return None, ("Não achei o rig: %s. Selecione o rig (clique nele) e envie de novo"
                      % motivo)
    if origem == "auto":
        # o botão Bake do RBX Animations lê o rig do painel: deixa o painel apontando pro
        # mesmo rig (2.x/3.x no PropertyGroup, 1.x direto na cena)
        scene = context.scene
        holder = getattr(scene, "rbx_anim_settings", None)
        if holder is None and hasattr(scene, "rbx_anim_armature"):
            holder = scene
        try:
            if holder is not None:
                holder.rbx_anim_armature = ao.name
        except Exception:
            pass

    wm = context.window_manager
    if mod is not None and hasattr(mod, "serialize"):
        try:
            if hasattr(mod, "get_scene_fps") and hasattr(mod, "set_scene_fps"):
                mod.set_scene_fps(mod.get_scene_fps())
            serialized = mod.serialize(ao)
        except Exception as e:
            return None, "Bake falhou: %s" % e
        if not serialized:
            return None, "Bake falhou: o RBX Animations não devolveu a animação"
        raw = json.dumps(serialized, separators=(",", ":"))
        b64 = base64.b64encode(zlib.compress(raw.encode("utf-8"))).decode("ascii")
        try:
            wm.clipboard = b64  # igual ao botao Bake: da pra colar no Roblox tambem
        except Exception:
            pass
    elif hasattr(bpy.types, "OBJECT_OT_rbxanims_bake"):
        # versao do RBX Animations sem o modulo esperado: usa o botao e le o clipboard
        try:
            wm.clipboard = ""
            bpy.ops.object.rbxanims_bake()
            b64 = wm.clipboard
            if not b64:
                return None, "Bake falhou: o RBX Animations não deixou a animação no clipboard"
            serialized = json.loads(zlib.decompress(base64.b64decode(b64)))
        except Exception as e:
            return None, "Bake falhou: %s" % e
    else:
        return None, "Addon RBX Animations (Roblox Animations) não está ativo"

    if not isinstance(serialized, dict) or not serialized.get("kfs"):
        return None, "Bake vazio: a animação não tem keyframes"
    scene = context.scene
    info = {
        "duracao": round(float(serialized.get("t", 0.0)), 3),
        "keyframes": len(serialized["kfs"]),
        "fps": round(scene.render.fps / scene.render.fps_base, 3),
        "rig": ao.name,
        "action": _action_name(ao) or _action_name(_validation_target(context)),
        "rig_origem": origem,
        "rig_motivo": motivo,
    }
    return b64, info


def _rig_da_entrega(context, ao):
    """Medidas do rig para o site tocar a dança em 3D num boneco de blocos:
    ossos Motor6D, quem é pai de quem, posição de repouso, a transformação fixa
    de quem não é animado e a caixa de cada peça.
    Devolve (rig, motivo). rig é None se não deu nem para ler o esqueleto; motivo diz
    o que faltou (vazio quando veio completo). Sem as caixas o esqueleto vai mesmo assim:
    o site completa com as caixas do boneco padrão."""
    mod = _rbx_module()
    if mod is None or ao is None:
        return None, "RBX Animations sem o módulo de bake"
    try:
        import importlib
        from mathutils import Matrix, Vector
        ser = importlib.import_module(mod.__name__.rsplit(".operators", 1)[0] + ".animation.serialization")
        back = ser.get_transform_to_blender().inverted()
    except Exception as e:
        return None, "RBX Animations sem serialization: %s" % e

    def mat(v):
        if isinstance(v, Matrix):
            return v
        try:
            return Matrix(tuple(tuple(r) for r in v))
        except Exception:
            return Matrix.Identity(4)

    cf = lambda m: [round(x, 5) for x in ser.mat_to_cf(m)]
    m6 = lambda pb: all(k in pb.bone for k in ("transform", "transform1", "nicetransform"))
    ident = [0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1]
    scene = context.scene
    frame = scene.frame_current
    # as malhas das peças podem seguir outro armature (o de controle): no repouso, todos
    armaduras = [o for o in bpy.data.objects if o.type == 'ARMATURE']
    pose_pos = {o.name: o.data.pose_position for o in armaduras}
    motivos = []
    try:
        base = {pb.name: back @ (mat(pb.bone["transform"]) @ mat(pb.bone["transform1"]))
                for pb in ao.pose.bones if m6(pb)}
        if not base:
            return None, "o rig '%s' não tem osso Motor6D" % ao.name

        # transformação de cada osso no primeiro frame: é o que vale para quem não vem na animação
        fixo = {}
        try:
            scene.frame_set(scene.frame_start)
            ev = ao.evaluated_get(context.evaluated_depsgraph_get())
            fixo = ser.serialize_animation_state(ev, back, {}) or {}
        except Exception as e:
            motivos.append("sem a pose fixa (%s)" % e)

        # caixa de cada peça, medida no repouso contra a posição real do osso
        for o in armaduras:
            o.data.pose_position = 'REST'
        context.view_layer.update()

        def inv_de(nome):
            pb = ao.pose.bones[nome]
            return (back @ (pb.matrix @ mat(pb.bone["nicetransform"]).inverted())).inverted() @ back

        caixa = {}
        malhas = [o for o in bpy.data.objects if o.type == 'MESH']
        try:
            # 1) uma malha por peça: filha do osso, ou com o nome da peça
            for o in malhas:
                dono = o.parent_bone if (o.parent == ao and o.parent_type == 'BONE') else ""
                if not dono and o.name.endswith("_rig"):
                    dono = o.name[:-4]
                if not dono and o.name in base:
                    dono = o.name
                if dono not in base or dono in caixa:
                    continue
                inv = inv_de(dono)
                cs = [inv @ (o.matrix_world @ Vector(c)) for c in o.bound_box]
                caixa[dono] = [[round(min(c[i] for c in cs), 5) for i in range(3)],
                               [round(max(c[i] for c in cs), 5) for i in range(3)]]
            # 2) malha com pele (grupos de vértices com o nome dos ossos): a caixa de cada peça
            #    sai dos vértices em que aquele osso pesa mais
            soltas = {}
            for o in malhas:
                if not o.vertex_groups or len(o.data.vertices) > 300000:
                    continue
                grupos = {g.index: g.name for g in o.vertex_groups
                          if g.name in base and g.name not in caixa}
                if not grupos:
                    continue
                if not (o.parent in armaduras or any(
                        m.type == 'ARMATURE' and m.object in armaduras for m in o.modifiers)):
                    continue
                invs = {n: inv_de(n) for n in set(grupos.values())}
                mw = o.matrix_world
                for v in o.data.vertices:
                    dono, peso = None, 0.0
                    for ge in v.groups:
                        if ge.weight > peso and ge.group in grupos:
                            dono, peso = grupos[ge.group], ge.weight
                    if dono is None:
                        continue
                    p = invs[dono] @ (mw @ v.co)
                    lim = soltas.get(dono)
                    if lim is None:
                        soltas[dono] = [[p[0], p[1], p[2]], [p[0], p[1], p[2]]]
                    else:
                        for i in range(3):
                            if p[i] < lim[0][i]:
                                lim[0][i] = p[i]
                            if p[i] > lim[1][i]:
                                lim[1][i] = p[i]
            for dono, lim in soltas.items():
                caixa[dono] = [[round(x, 5) for x in lim[0]], [round(x, 5) for x in lim[1]]]
        except Exception as e:
            motivos.append("erro medindo as peças (%s)" % e)

        ossos = []
        for pb in ao.pose.bones:
            if not m6(pb):
                continue
            pai = pb.parent.name if (pb.parent and m6(pb.parent)) else None
            item = {"n": pb.name, "p": pai,
                    "b": cf(base[pai].inverted() @ base[pb.name]) if pai else cf(base[pb.name])}
            f = fixo.get(pb.name)
            if f and max(abs(x - y) for x, y in zip(f, ident)) > 1e-6:
                item["f"] = [round(x, 5) for x in f]
            if pb.name in caixa:
                item["c"] = caixa[pb.name]
            ossos.append(item)
        if not caixa:
            motivos.append("nenhuma malha de peça achada no rig '%s' (%d malhas no arquivo)"
                           % (ao.name, len(malhas)))
        return {"formato": "rig/1", "ossos": ossos}, "; ".join(motivos)
    except Exception as e:
        return None, "erro lendo o rig: %s" % e
    finally:
        for o in armaduras:
            o.data.pose_position = pose_pos.get(o.name, 'POSE')
        scene.frame_set(frame)
        context.view_layer.update()


def _delivery_validation(context):
    """Roda o Validar Dança e devolve o resultado, pra ir junto na entrega.
    Valida o rig que está sendo entregue (o do RBX Animations), mesmo que outro
    objeto esteja selecionado."""
    alvo = _rbx_armature(context)
    if alvo is None or not any(n in alvo.pose.bones for n in R15_PARENT):
        alvo = _validation_target(context)
    if alvo is None:
        return {"rodou": False, "passou": False, "resumo": "sem armature para validar"}
    try:
        with context.temp_override(object=alvo, active_object=alvo):
            bpy.ops.armflip.validate()
    except Exception as e:
        why = str(e).strip()
        if why.startswith("Error: "):
            why = why[7:]
        return {"rodou": False, "passou": False, "resumo": "não validou: %s" % why}
    st = context.scene.armflip_val
    linhas = [{"rotulo": r.label, "texto": r.text, "ok": bool(r.ok), "pulou": bool(r.skipped),
               "osso": r.bone, "vezes": int(r.count)} for r in context.scene.armflip_val_rows]
    return {"rodou": True, "passou": bool(st.passed), "resumo": st.summary, "alvo": st.target,
            "linhas": linhas}


def _delivery_url(override):
    """Endereco do servidor de entregas. Levanta ValueError com a mensagem do painel."""
    url = (override or DELIVERY_URL_ENV).strip()
    if not url:
        try:
            cfg = json.loads(_http_get(DELIVERY_CONFIG_URL, 12))
        except Exception:
            raise ValueError("Não deu pra achar o servidor de entrega. Confira a internet")
        url = str(cfg.get("url") or "").strip() if isinstance(cfg, dict) else ""
    if not url:
        raise ValueError("A entrega ainda não foi ligada pelo dono. Tente mais tarde")
    parts = urllib.parse.urlsplit(url)
    local = parts.hostname in ("127.0.0.1", "localhost")
    if parts.scheme != "https" and not (parts.scheme == "http" and local):
        raise ValueError("Endereço de entrega inválido")
    return url


def _send_delivery(override, payload):
    """Manda a entrega pro servidor. Devolve True se ja existia (revisao nova).
    Levanta ValueError com a mensagem que vai pro painel."""
    url = _delivery_url(override)
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST", headers={
        "User-Agent": "FlipTool-Blender-Entrega",
        "Content-Type": "application/json; charset=utf-8",
    })
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            out = json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        why = ""
        try:
            why = str(json.loads(e.read() or b"{}").get("erro") or "")
        except Exception:
            pass
        raise ValueError(why or "Servidor de entrega respondeu erro %d" % e.code)
    except (urllib.error.URLError, OSError):
        raise ValueError("Servidor de entrega fora do ar. Tente de novo mais tarde")
    except ValueError:
        raise ValueError("Servidor de entrega respondeu algo estranho. Avise o dono")
    if not isinstance(out, dict) or not out.get("ok"):
        raise ValueError(str((out or {}).get("erro") or "") or "Servidor não confirmou a entrega")
    return bool(out.get("revisao"))


# ---------------------------------------------------------------------------
# "Já enviada": o painel avisa quando a dança (ou o mesmo arquivo .blend com outro
# nome) já foi entregue, e reenviar passa a pedir confirmação. Duas fontes:
#  - o servidor de entregas, que responde sim/não para o nome de quem envia + dança
#    (vale também para o que saiu de outro computador);
#  - a anotação deste computador (flip_tool_enviadas.json na pasta de config do
#    Blender), usada quando o servidor não respondeu.
# ---------------------------------------------------------------------------
QUERY_FORMAT = "fliptool-consulta/1"
# FLIPTOOL_SENT_FILE troca o arquivo da anotação (usado nos testes)
SENT_FILE_ENV = os.environ.get("FLIPTOOL_SENT_FILE", "")
SENT_TTL = 120.0    # resposta do servidor vale por 2 minutos
SENT_RETRY = 45.0   # sem resposta: tenta de novo depois disto

_sent = {"local": None, "srv": {}, "want": None, "busy": False, "dirty": False, "url": {}}


def _sent_path():
    if SENT_FILE_ENV:
        return SENT_FILE_ENV
    try:
        base = bpy.utils.user_resource('CONFIG')
    except Exception:
        base = ""
    return os.path.join(base, "flip_tool_enviadas.json") if base else ""


def _sent_load():
    if _sent["local"] is None:
        itens = []
        try:
            with open(_sent_path(), "r", encoding="utf-8") as f:
                data = json.load(f)
            itens = [i for i in data.get("itens", []) if isinstance(i, dict)]
        except Exception:
            pass
        _sent["local"] = itens
    return _sent["local"]


def _sent_record(path, person, dance, blend_path, when):
    """Anota neste computador que a dança saiu daqui. Roda na thread do envio: não usa o bpy."""
    itens = [i for i in _sent_load() if not (i.get("pessoa") == person and i.get("danca") == dance)]
    itens.append({"pessoa": person, "danca": dance, "arquivo": blend_path or "", "em": when})
    del itens[:-3000]
    _sent["local"] = itens
    if not path:
        return
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".novo"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"v": 1, "itens": itens}, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        pass  # sem a anotação o servidor ainda responde


def _sent_key(person, dance, blend_path):
    return (person, dance, os.path.basename(blend_path or ""))


def _same_file(a, b):
    return bool(a) and bool(b) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _sent_state(person, dance, blend_path):
    """O que se sabe desta dança. None: não foi enviada. Senão um dict:
    quando (data ISO ou ""), danca (nome com que foi), mesmo_nome, onde ('site' ou 'aqui')."""
    if not person or not dance:
        return None
    srv = _sent["srv"].get(_sent_key(person, dance, blend_path))
    if srv is not None and srv.get("existe") is not None:
        if srv["existe"]:
            return {"quando": srv.get("em", ""), "danca": dance, "mesmo_nome": True, "onde": "site"}
        outras = srv.get("outras") or []
        if outras:
            return {"quando": outras[0].get("em", ""), "danca": outras[0].get("danca", ""),
                    "mesmo_nome": False, "onde": "site"}
        return None  # o servidor respondeu que não tem: vale mais que a anotação daqui
    outro = None
    for i in reversed(_sent_load()):
        if i.get("pessoa") != person:
            continue
        if i.get("danca") == dance:
            return {"quando": str(i.get("em") or ""), "danca": dance, "mesmo_nome": True, "onde": "aqui"}
        if outro is None and _same_file(str(i.get("arquivo") or ""), blend_path):
            outro = {"quando": str(i.get("em") or ""), "danca": str(i.get("danca") or ""),
                     "mesmo_nome": False, "onde": "aqui"}
    return outro


def _fmt_when(iso):
    """'2026-12-10T18:13:38Z' -> '10/12 às 15:13' no horário do computador; '' se não der."""
    try:
        import calendar
        t = calendar.timegm(time.strptime(str(iso), "%Y-%m-%dT%H:%M:%SZ"))
        lt = time.localtime(t)  # o strftime do Windows não aceita acento no formato
        return "%s às %s" % (time.strftime("%d/%m", lt), time.strftime("%H:%M", lt))
    except Exception:
        return ""


def _delivery_url_cached(override):
    k = (override or "").strip()
    got = _sent["url"].get(k)
    if got and time.time() - got[1] < 600:
        return got[0]
    url = _delivery_url(override)
    _sent["url"][k] = (url, time.time())
    return url


def _delivery_url_known(override):
    k = (override or "").strip()
    return bool(k or DELIVERY_URL_ENV or k in _sent["url"])


def _sent_query(override, person, dance, blend_name, timeout):
    """Pergunta ao servidor se a dança já está lá. existe None = não deu pra saber."""
    out = {"t": time.time(), "existe": None, "em": "", "outras": []}
    try:
        url = _delivery_url_cached(override)
        data = json.dumps({"formato": QUERY_FORMAT, "entregador": person, "danca": dance,
                           "arquivo_blend": blend_name}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST", headers={
            "User-Agent": "FlipTool-Blender-Entrega",
            "Content-Type": "application/json; charset=utf-8",
        })
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ans = json.loads(resp.read() or b"{}")
        if isinstance(ans, dict) and ans.get("ok") and isinstance(ans.get("existe"), bool):
            out["existe"] = ans["existe"]
            out["em"] = str(ans.get("recebido_em") or "")
            out["outras"] = [{"danca": str(o.get("danca") or ""), "em": str(o.get("recebido_em") or "")}
                             for o in (ans.get("outras") or [])
                             if isinstance(o, dict) and o.get("danca")][:3]
    except Exception:
        pass  # sem internet, servidor antigo ou fora do ar: fica sem saber
    return out


def _sent_thread(key, override):
    try:
        _sent["srv"][key] = _sent_query(override, key[0], key[1], key[2], 8)
        if len(_sent["srv"]) > 400:
            for k in sorted(_sent["srv"], key=lambda k: _sent["srv"][k]["t"])[:200]:
                _sent["srv"].pop(k, None)
    finally:
        _sent["busy"] = False
        _sent["dirty"] = True


def _sent_tick():
    """Timer: confere no servidor a dança que o painel está mostrando agora."""
    if _sent["dirty"]:
        _sent["dirty"] = False
        _redraw_panels()
    want = _sent["want"]
    if want and not _sent["busy"] and time.time() - want[2] < 30 \
            and getattr(bpy.app, "online_access", True):
        key, override = want[0], want[1]
        got = _sent["srv"].get(key)
        if got is None or time.time() - got["t"] > (SENT_TTL if got.get("existe") is not None else SENT_RETRY):
            _sent["busy"] = True
            threading.Thread(target=_sent_thread, args=(key, override), daemon=True).start()
    return 1.5


def _sent_now(override, person, dance, blend_path):
    """Estado na hora do clique: espera a conferência que já está rodando (até 3 s) ou
    pergunta na hora, quando o endereço do servidor já é conhecido."""
    key = _sent_key(person, dance, blend_path)
    got = _sent["srv"].get(key)
    if (got is None or got.get("existe") is None) and getattr(bpy.app, "online_access", True):
        if _sent["busy"]:
            fim = time.time() + 3.0
            while _sent["busy"] and time.time() < fim:
                time.sleep(0.05)
        elif _delivery_url_known(override):
            _sent["srv"][key] = _sent_query(override, person, dance, key[2], 4)
    return _sent_state(person, dance, blend_path)


def _delivery_thread(override, dance, payload, sent_path, blend_path):
    try:
        again = _send_delivery(override, payload)
        person = payload["entregador"]
        _sent_record(sent_path, person, dance, blend_path, payload["enviado_em"])
        _sent["srv"][_sent_key(person, dance, blend_path)] = {
            "t": time.time(), "existe": True, "em": payload["enviado_em"], "outras": []}
        _dlv.update(state="DONE", msg="Enviado: %s%s"
                    % (dance, " (atualizou a que já estava lá)" if again else ""))
    except ValueError as e:
        _dlv.update(state="ERROR", msg=str(e))
    except Exception as e:  # sem internet, tempo esgotado etc.
        _dlv.update(state="ERROR", msg="Não deu pra enviar: %s" % e)


def _watch_delivery():
    _redraw_panels()
    return 0.3 if _dlv["state"] == "SENDING" else None


class ARMFLIP_OT_deliver(bpy.types.Operator):
    bl_idname = "armflip.deliver"
    bl_label = "Enviar dança"
    bl_description = ("Faz o bake do RBX Animations e entrega a dança pro dono, com o seu nome e o "
                      "nome da dança. Não precisa de conta nem de token. O bake também fica no clipboard. "
                      "Se a dança já foi enviada, pede confirmação antes de reenviar")

    @classmethod
    def poll(cls, context):
        return _dlv["state"] != "SENDING"

    def invoke(self, context, event):
        # dança que já está com o dono: só reenvia depois de a pessoa confirmar
        prefs = _prefs(context)
        person = _safe_name(prefs.entregador) if prefs is not None else ""
        dance = _safe_name(context.scene.armflip_dlv.dance_name) or _default_dance_name(context)
        self._ja = _sent_now(prefs.endereco, person, dance, bpy.data.filepath) \
            if (person and dance) else None
        if not self._ja:
            return self.execute(context)
        self._dance = dance
        wm = context.window_manager
        mesmo = self._ja.get("mesmo_nome")
        try:  # título e texto do botão: Blender 4.1 em diante
            return wm.invoke_props_dialog(
                self, width=460,
                title="Esta dança já foi enviada" if mesmo else "Este arquivo já foi enviado",
                confirm_text="Reenviar e atualizar" if mesmo else "Enviar mesmo assim")
        except TypeError:
            return wm.invoke_props_dialog(self, width=460)

    def draw(self, context):
        ja = getattr(self, "_ja", None) or {}
        dance = getattr(self, "_dance", "")
        quando = _fmt_when(ja.get("quando", ""))
        em = (" em %s" % quando) if quando else ""
        col = self.layout.column()
        if ja.get("mesmo_nome"):
            col.label(text="Você já enviou \"%s\"%s." % (dance[:60], em), icon='INFO')
            col.label(text="Ela já está com o dono: não precisa enviar de novo.")
            col.label(text="Reenviar troca a que está lá pela versão de agora.")
        else:
            col.label(text="Este arquivo já foi enviado%s com outro nome:" % em, icon='ERROR')
            col.label(text="      %s" % str(ja.get("danca", ""))[:70])
            col.label(text="Enviar agora como \"%s\" deixa duas danças iguais lá." % dance[:50])
            col.label(text="Para atualizar a que já está lá: cancele e clique em \"Usar o nome já enviado\".")

    def _fail(self, msg):
        _dlv.update(state="ERROR", msg=msg)
        self.report({'ERROR'}, msg)
        return {'CANCELLED'}

    def execute(self, context):
        prefs = _prefs(context)
        if prefs is None:
            return self._fail("Instale o Flip Tool como addon para poder enviar")
        person = _safe_name(prefs.entregador)
        if not person:
            return self._fail("Escreva o seu nome antes de enviar")
        if not getattr(bpy.app, "online_access", True):
            return self._fail("Ligue 'Allow Online Access' em Preferences > System")
        dance = _safe_name(context.scene.armflip_dlv.dance_name) or _default_dance_name(context)
        if not dance:
            return self._fail("Escreva o nome da dança")

        validation = _delivery_validation(context)
        b64, info = _bake(context)
        if b64 is None:
            return self._fail(info)

        payload = {
            "formato": DELIVERY_FORMAT,
            "danca": dance,
            "entregador": person,
            "enviado_em": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "duracao": info["duracao"],
            "keyframes": info["keyframes"],
            "fps": info["fps"],
            "rig": info["rig"],
            "action": info["action"],
            "arquivo_blend": os.path.basename(bpy.data.filepath),
            "validacao": validation,
            "fliptool": ".".join(map(str, _current_version())),
            "blender": bpy.app.version_string,
            "bake": b64,
        }
        rig, rig_motivo = _rig_da_entrega(context, _rbx_armature(context))
        if rig:
            payload["rig3d"] = rig  # "rig" já é o nome do armature
        if rig_motivo:
            payload["rig3d_motivo"] = rig_motivo[:160]  # o site mostra por que o 3D veio sem medidas
        _dlv.update(state="SENDING", msg="Enviando %s..." % dance)
        threading.Thread(target=_delivery_thread,
                         args=(prefs.endereco, dance, payload, _sent_path(), bpy.data.filepath),
                         daemon=True).start()
        if not bpy.app.timers.is_registered(_watch_delivery):
            bpy.app.timers.register(_watch_delivery, first_interval=0.3)
        if info.get("rig_origem") == "auto":
            self.report({'WARNING'}, "Rig do painel do RBX Animations não lido (%s); usei '%s'"
                        % (info.get("rig_motivo") or "?", info["rig"]))
        if validation["rodou"] and not validation["passou"]:
            self.report({'WARNING'}, "Enviando, mas a dança reprovou na validação do Roblox")
        return {'FINISHED'}


class ARMFLIP_OT_use_sent_name(bpy.types.Operator):
    bl_idname = "armflip.use_sent_name"
    bl_label = "Usar o nome já enviado"
    bl_description = ("Põe no campo Dança o nome com que este arquivo já foi enviado, "
                      "para o reenvio atualizar aquela em vez de criar outra")
    bl_options = {'INTERNAL'}

    name: bpy.props.StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        if not self.name:
            return {'CANCELLED'}
        context.scene.armflip_dlv.dance_name = self.name
        return {'FINISHED'}


def _draw_delivery(layout, context):
    box = layout.box()
    box.label(text="Entrega", icon='EXPORT')
    prefs = _prefs(context)
    if prefs is None:
        box.label(text="Instale o Flip Tool como addon para enviar", icon='ERROR')
        return
    dlv = context.scene.armflip_dlv

    col = box.column(align=True)
    col.prop(prefs, "entregador", icon='USER')
    col.prop(dlv, "dance_name", icon='ACTION')
    # sempre mostra o nome que vai ser enviado: campo preenchido vence o nome do arquivo,
    # e um nome antigo esquecido no campo fica visível antes de enviar
    final = _safe_name(dlv.dance_name) or _default_dance_name(context)
    origem = "campo acima" if _safe_name(dlv.dance_name) else "nome do arquivo"
    box.label(text="Vai como: %s  (%s)" % (final or "(sem nome)", origem))

    # já enviada: o botão grande fica apagado e reenviar pede confirmação
    person = _safe_name(prefs.entregador)
    blend = bpy.data.filepath
    ja = _sent_state(person, final, blend) if final else None
    # o timer (_sent_tick) confere no servidor a dança que está aparecendo aqui
    _sent["want"] = (_sent_key(person, final, blend), prefs.endereco, time.time()) \
        if (person and final) else None
    if ja and _dlv["state"] != "SENDING":
        quando = _fmt_when(ja.get("quando", ""))
        em = (" em %s" % quando) if quando else ""
        aviso = box.column(align=True)
        if ja["mesmo_nome"]:
            aviso.label(text="Já enviada%s" % em, icon='CHECKMARK')
            aviso.label(text="Chegou: não precisa enviar de novo")
        else:
            aviso.alert = True
            aviso.label(text="Este arquivo já foi enviado%s" % em, icon='ERROR')
            aviso.label(text="com o nome: %s" % ja["danca"][:60])
            aviso.operator(ARMFLIP_OT_use_sent_name.bl_idname, icon='PASTEDOWN').name = ja["danca"]
        row = box.row()
        row.scale_y = 1.4
        row.enabled = False
        row.operator(ARMFLIP_OT_deliver.bl_idname, text="Já enviada", icon='CHECKMARK')
        box.operator(ARMFLIP_OT_deliver.bl_idname, icon='FILE_REFRESH',
                     text="Reenviar para atualizar" if ja["mesmo_nome"] else "Enviar com o nome novo")
    else:
        row = box.row()
        row.scale_y = 1.4
        row.operator(ARMFLIP_OT_deliver.bl_idname, icon='URL')

    state = _dlv["state"]
    if _dlv["msg"]:
        line = box.row()
        line.alert = state == "ERROR"
        icon = {'SENDING': 'SORTTIME', 'DONE': 'CHECKMARK', 'ERROR': 'ERROR'}.get(state, 'INFO')
        line.label(text=_dlv["msg"][:90], icon=icon)


classes = (ARMFLIP_ValRow, ARMFLIP_ValSettings,
           ARMFLIP_Prefs, ARMFLIP_Delivery, ARMFLIP_OT_deliver, ARMFLIP_OT_use_sent_name,
           ARMFLIP_OT_update_check, ARMFLIP_OT_update_install, ARMFLIP_OT_update_reload,
           ARMFLIP_OT_flip_reset, ARMFLIP_OT_aimspace,
           ARMFLIP_OT_delete_source, ARMFLIP_OT_elbow_x,
           ARMFLIP_OT_validate, ARMFLIP_OT_fetch_limits, ARMFLIP_OT_val_goto,
           ARMFLIP_PT_panel)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.armflip_val = bpy.props.PointerProperty(type=ARMFLIP_ValSettings)
    bpy.types.Scene.armflip_val_rows = bpy.props.CollectionProperty(type=ARMFLIP_ValRow)
    bpy.types.Scene.armflip_dlv = bpy.props.PointerProperty(type=ARMFLIP_Delivery)
    if not bpy.app.background:
        bpy.app.timers.register(_startup_check, first_interval=3.0)
        bpy.app.timers.register(_sent_tick, first_interval=2.0, persistent=True)


def unregister():
    for fn in (_startup_check, _watch_state, _watch_delivery, _sent_tick):
        if bpy.app.timers.is_registered(fn):
            bpy.app.timers.unregister(fn)
    del bpy.types.Scene.armflip_dlv
    del bpy.types.Scene.armflip_val_rows
    del bpy.types.Scene.armflip_val
    for c in reversed(classes):
        bpy.utils.unregister_class(c)


if __name__ == "__main__":
    register()
