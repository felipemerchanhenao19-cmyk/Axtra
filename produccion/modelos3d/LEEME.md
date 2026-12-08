# Platos en 3D desde una foto (gratis, en CPU)

Convierte la foto de un plato en un modelo `.glb` para «Ver en 3D» y realidad aumentada.
Usa TripoSR (código abierto, licencia MIT); ~35 s por plato en una CPU de 4 núcleos, sin GPU y sin pagar créditos.

## Preparar (una vez)
```bash
git clone --depth 1 https://github.com/VAST-AI-Research/TripoSR.git triposr
python3 -m venv venv3d
venv3d/bin/pip install torch torchvision "transformers==4.35.0" trimesh omegaconf einops huggingface-hub \
    rembg onnxruntime pillow scikit-image xatlas fast-simplification scipy
```
`torchmcubes` no compila sin CUDA: en `triposr/tsr/models/isosurface.py` cambiar
`from torchmcubes import marching_cubes` por la versión con scikit-image:
```python
from skimage.measure import marching_cubes as _mc_skimage
def marching_cubes(vol, level):
    v, f, _, _ = _mc_skimage(vol.cpu().numpy(), level)
    v = np.ascontiguousarray(v[:, ::-1])
    return torch.from_numpy(v.astype(np.float32)), torch.from_numpy(f[:, ::-1].astype(np.int64).copy())
```

## Generar
Un plato por proceso (en lote se queda sin memoria):
```bash
ROT="x:0" venv3d/bin/python hacer3d.py crudos foto_del_plato.jpg
venv3d/bin/python ajustar.py crudos listos ajustes.json      # orienta, tamaño real, limpia y aligera (~490 KB)
```
En `ajustes.json`, por plato: `rot` (giros), `tam` (`["ancho", 0.26]` en metros o `["alto", 0.15]` para vasos),
`nivelar` (platos servidos), `vertical` (vasos y copas), `omitir`.

## Qué foto sirve
- Bien: un solo plato o vaso, foto en ángulo de ~45° (como lo ve el comensal), fondo despejado.
- Mal: fotos tomadas desde arriba (sale una «pared»), varios platos mezclados, fondos cargados.
