"""Foto de un plato → modelo 3D .glb (TripoSR en CPU, sin servicios de pago).
Uso: python hacer3d.py SALIDA foto1.jpg [foto2.jpg ...]   (o --ids para usar las fotos de la carta)
"""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "triposr"))
import numpy as np
import rembg
import torch
import trimesh
from PIL import Image
from tsr.system import TSR
from tsr.utils import remove_background, resize_foreground

torch.set_num_threads(os.cpu_count() or 4)
salida = sys.argv[1]
fotos = sys.argv[2:]
os.makedirs(salida, exist_ok=True)
RES = int(os.getenv("MC_RES", "192"))
CARAS = int(os.getenv("CARAS", "40000"))
# Giros (eje, grados) en orden, p. ej. ROT="x:-90;y:90"
ROT = [({"x": [1, 0, 0], "y": [0, 1, 0], "z": [0, 0, 1]}[g.split(":")[0]], float(g.split(":")[1])) for g in os.getenv("ROT", "x:-90").split(";") if g]

t0 = time.time()
modelo = TSR.from_pretrained("stabilityai/TripoSR", config_name="config.yaml", weight_name="model.ckpt")
modelo.renderer.set_chunk_size(8192)
modelo.to("cpu")
sesion = rembg.new_session()
print(f"modelo cargado en {time.time() - t0:.0f}s", flush=True)

for ruta in fotos:
    nombre = os.path.splitext(os.path.basename(ruta))[0]
    t = time.time()
    img = remove_background(Image.open(ruta).convert("RGB"), sesion)
    img = resize_foreground(img, 0.85)
    a = np.array(img).astype(np.float32) / 255.0
    a = a[:, :, :3] * a[:, :, 3:4] + (1 - a[:, :, 3:4]) * 0.5
    img = Image.fromarray((a * 255.0).astype(np.uint8))
    img.save(f"{salida}/{nombre}_entrada.png")
    with torch.no_grad():
        codigos = modelo([img], device="cpu")
    malla = modelo.extract_mesh(codigos, True, resolution=RES)[0]
    # TripoSR deja el objeto con Z hacia arriba; los visores 3D/AR (glTF) usan Y hacia arriba.
    for eje, grados in ROT:
        malla.apply_transform(trimesh.transformations.rotation_matrix(np.radians(grados), eje))
    colores = malla.visual.vertex_colors.copy(); puntos = malla.vertices.copy()
    if len(malla.faces) > CARAS:
        try:
            malla = malla.simplify_quadric_decimation(face_count=CARAS)
            from scipy.spatial import cKDTree        # la simplificación pierde los colores: se copian del vértice original más cercano
            _, idx = cKDTree(puntos).query(malla.vertices)
            malla.visual = trimesh.visual.ColorVisuals(malla, vertex_colors=colores[idx])
        except Exception as e:
            print("  (sin simplificar:", e, ")")
    trimesh.repair.fix_normals(malla)
    # Tamaño real aproximado: un plato de ~26 cm de diámetro, apoyado en la mesa (y = 0).
    ext = malla.bounding_box.extents
    malla.apply_scale(0.26 / max(ext[0], ext[2]))
    malla.apply_translation([-malla.bounds[:, 0].mean(), -malla.bounds[0, 1], -malla.bounds[:, 2].mean()])
    malla.export(f"{salida}/{nombre}{os.getenv('SUFIJO', '')}.glb")
    print(f"{nombre}: {len(malla.faces)} caras, {os.path.getsize(f'{salida}/{nombre}.glb') // 1024} KB, {time.time() - t:.0f}s", flush=True)
