"""Fast Blender workbench multi-view render for a body (+ optional basic clothing mesh).
Usage: blender -b -P scripts/render_blender.py -- <json_jobs>
json_jobs: file containing list of jobs [{"body": obj, "cloth": optional obj, "out": prefix, "views": [...], "res":[w,h]}]
Renders same 3D mesh from multiple orthographic cameras; background transparent RGBA."""
import bpy, sys, os, math, json
argv=sys.argv[sys.argv.index('--')+1:]
jobs=json.load(open(argv[0]))
for job in jobs:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    def imp(path,name,color,rough=0.7):
        before=set(bpy.data.objects)
        bpy.ops.wm.obj_import(filepath=path, forward_axis='Y', up_axis='Z', use_split_objects=False, use_split_groups=False)
        new=[o for o in bpy.data.objects if o not in before]
        ob=new[0]; ob.name=name
        for p in ob.data.polygons: p.use_smooth=True
        mat=bpy.data.materials.new(name+'Mat'); mat.use_nodes=True
        bsdf=mat.node_tree.nodes.get('Principled BSDF')
        bsdf.inputs['Base Color'].default_value=(*color,1); bsdf.inputs['Roughness'].default_value=rough
        mat.diffuse_color=(*color,1)
        ob.data.materials.clear(); ob.data.materials.append(mat)
        return ob
    bcol=tuple(job.get('body_color',[0.78,0.66,0.58]))
    body=imp(job['body'],'Body',bcol,0.8)
    if job.get('cloth') and os.path.exists(job['cloth']):
        imp(job['cloth'],'Cloth',(0.90,0.91,0.93),0.9)
    zs=[v.co.z for v in body.data.vertices]
    zmin=min(zs); zmax=max(zs); H=zmax-zmin
    s=bpy.context.scene
    s.render.engine='BLENDER_WORKBENCH'
    s.display.shading.light='STUDIO'
    s.display.shading.color_type='MATERIAL'
    s.display.shading.show_shadows=False
    s.display.shading.show_cavity=True
    s.display.shading.cavity_type='WORLD'
    s.display.shading.curvature_ridge_factor=1.0; s.display.shading.curvature_valley_factor=1.0
    s.display.shading.studiolight_rotate_z=0.6
    s.display.render_aa='5'
    rx,ry=job.get('res',[360,540]); s.render.resolution_x=rx; s.render.resolution_y=ry; s.render.resolution_percentage=100
    s.render.film_transparent=True
    s.render.image_settings.file_format='PNG'; s.render.image_settings.color_mode='RGBA'
    s.view_settings.view_transform='Standard'
    w=bpy.data.worlds.new('W'); w.use_nodes=True; s.world=w
    w.node_tree.nodes['Background'].inputs[0].default_value=(0.95,0.96,0.98,1)
    cam=bpy.data.objects.new('C', bpy.data.cameras.new('C')); s.collection.objects.link(cam); s.camera=cam
    cam.data.type='ORTHO'; cam.data.ortho_scale=H*1.12
    cz=H*0.5; dist=H*3.0
    CAMS={'front':((0,-dist,cz),(math.pi/2,0,0)),'side':((dist,0,cz),(math.pi/2,0,math.pi/2)),'back':((0,dist,cz),(math.pi/2,0,math.pi)),'quarter':((dist*0.707,-dist*0.707,cz),(math.pi/2,0,math.pi/4))}
    for v in job.get('views',['front','side','back','quarter']):
        loc,rot=CAMS[v]; cam.location=loc; cam.rotation_euler=rot
        s.render.filepath=f"{job['out']}_{v}.png"
        bpy.ops.render.render(write_still=True)
    print('RENDER_DONE',job['out'],flush=True)
