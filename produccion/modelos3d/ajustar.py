"""Pone cada modelo en su tamaño real, apoyado en la mesa, y lo guarda para la app."""
import json, os, sys
import numpy as np, trimesh
ent, sal = sys.argv[1], sys.argv[2]; os.makedirs(sal, exist_ok=True)
AJ = json.load(open(sys.argv[3]))
for pid, a in AJ.items():
    if a.get("omitir"): continue
    esc = trimesh.load(f"{ent}/{pid}.glb", force="mesh")
    # Fuera fragmentos sueltos (migas del fondo): quedan solo las piezas grandes.
    partes = esc.split(only_watertight=False)
    if len(partes) > 1:
        mayor = max(len(x.faces) for x in partes)
        esc = trimesh.util.concatenate([x for x in partes if len(x.faces) >= 0.04 * mayor])
    # Más liviano para el celular (~25 mil caras), conservando el color de cada punto.
    if len(esc.faces) > 25000:
        from scipy.spatial import cKDTree
        col, pts = esc.visual.vertex_colors.copy(), esc.vertices.copy()
        esc = esc.simplify_quadric_decimation(face_count=25000)
        esc.visual = trimesh.visual.ColorVisuals(esc, vertex_colors=col[cKDTree(pts).query(esc.vertices)[1]])
    for eje, g in a.get("rot", []):
        esc.apply_transform(trimesh.transformations.rotation_matrix(np.radians(g), {"x": [1,0,0], "y": [0,1,0], "z": [0,0,1]}[eje]))
    if a.get("nivelar"):
        # Plato servido: su eje más delgado (PCA) es la normal del plato → se lleva a la vertical (+Y).
        v = esc.vertices - esc.vertices.mean(0)
        n = np.linalg.eigh(v.T @ v)[1][:, 0]
        if n[1] < 0: n = -n
        esc.apply_transform(trimesh.geometry.align_vectors(n, [0, 1, 0]))
    if a.get("vertical"):
        # Vaso: su eje más largo va a la vertical; la boca (el extremo más ancho) arriba.
        v = esc.vertices - esc.vertices.mean(0)
        e = np.linalg.eigh(v.T @ v)[1][:, 2]
        t = v @ e
        arriba = np.ptp(v[t > np.percentile(t, 80)] - np.outer(t[t > np.percentile(t, 80)], e), axis=0).max()
        abajo = np.ptp(v[t < np.percentile(t, 20)] - np.outer(t[t < np.percentile(t, 20)], e), axis=0).max()
        if abajo > arriba: e = -e
        esc.apply_transform(trimesh.geometry.align_vectors(e, [0, 1, 0]))
    for eje, g in a.get("giro_final", [["y", -90]]):
        esc.apply_transform(trimesh.transformations.rotation_matrix(np.radians(g), {"x": [1,0,0], "y": [0,1,0], "z": [0,0,1]}[eje]))
    ext = esc.bounding_box.extents
    tipo, medida = a.get("tam", ["ancho", 0.26])
    esc.apply_scale(medida / (ext[1] if tipo == "alto" else max(ext[0], ext[2])))
    b = esc.bounds
    esc.apply_translation([-(b[0, 0] + b[1, 0]) / 2, -b[0, 1], -(b[0, 2] + b[1, 2]) / 2])
    esc.export(f"{sal}/{pid}.glb")
    print(pid, np.round(esc.bounding_box.extents, 3), os.path.getsize(f"{sal}/{pid}.glb") // 1024, "KB")
