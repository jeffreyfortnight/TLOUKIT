"""Offline Qt/OpenGL inspection of an exported GLB in its neutral pose.

Renderer (2026-11-09): OpenGL 3.3 core, not the old fixed-pipeline-compatible
2.1 path. The reason is quality, not novelty — the preview has to answer "what
will this look like in the game", and that needs a real light model:

* GGX/Smith/Schlick PBR with the metallic-roughness map the exporter already
  writes (G = roughness, B = metalness), so buckles and cloth stop looking alike;
* one shadow map for the key light with 3x3 PCF and a normal-space offset, so
  the face, the collar and the hair stop reading as a flat cut-out;
* a studio environment described by 9 spherical-harmonic coefficients built in
  ``studio_environment`` (gradient sky + three soft boxes). Diffuse ambient uses
  the cosine-convolved set, specular ambient the radiance set blurred by
  roughness — the sky/box values are the light rig, not character data;
* a skin branch keyed on the game's own material names (``.../head``,
  ``.../arms``, ``playerskin``): wrapped diffuse with curvature-dependent
  softness, and the scattered term tinted by the albedo itself, which is what
  makes a terminator read as skin instead of plastic;
* AgX display transform (minimal implementation by Benjamin Wrensch, MIT — see
  THIRD_PARTY_NOTICES.md), the transform Blender 4.x uses by default, so the
  preview and the owner's Blender reference stop disagreeing about contrast.

Rendering flags (textures, studio light, bones) and a mesh filter are runtime
switches — the CPU parse stays in the worker job.
"""
import math
import numpy as np
from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QImage, QMatrix4x4, QVector3D, QSurfaceFormat
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QProgressBar
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtOpenGL import (QOpenGLShaderProgram, QOpenGLShader, QOpenGLBuffer,
                              QOpenGLTexture, QOpenGLFramebufferObject,
                              QOpenGLFramebufferObjectFormat, QOpenGLVertexArrayObject,
                              QOpenGLVersionProfile, QOpenGLVersionFunctionsFactory)
from glb_validate import GlbReader
from jobs import Job

VERT = '''#version 330 core
layout(location = 0) in vec3 aPos;
layout(location = 1) in vec3 aNormal;
layout(location = 2) in vec2 aUV;
uniform mat4 uMVP;
out vec3 vN; out vec3 vP; out vec2 vUV;
void main() {
  vN = aNormal; vP = aPos; vUV = aUV;
  gl_Position = uMVP * vec4(aPos, 1.0);
}
'''

FRAG = '''#version 330 core
in vec3 vN; in vec3 vP; in vec2 vUV;
out vec4 fragColor;

uniform sampler2D uBase;
uniform sampler2D uRough;
uniform sampler2D uAO;
uniform sampler2D uNormal;
uniform sampler2D uShadow;
uniform sampler2D uSsao;

uniform vec3  uBaseFactor;
uniform vec3  uEye;
uniform vec3  uEnvAvg;
uniform float uRoughFactor;
uniform float uMetalFactor;
uniform float uAlphaFactor;
uniform float uTexelUV;
uniform float uTexelWorld;
uniform float uExposure;
uniform int   uHasNormal;
uniform int   uHasMR;
uniform int   uAlphaMode;
uniform int   uKind;          // 0 cloth, 1 skin, 2 hair, 3 eye
uniform int   uHairAxis;      // -1 = wide sheen, 0 = strand along U, 1 = along V
uniform int   uStudio;
uniform int   uShadowOn;
uniform int   uUseTexture;
uniform int   uSsaoOn;
uniform vec2  uScreen;
uniform vec3  uLightDir[3];
uniform vec3  uLightColor[3];
uniform mat4  uShadowMat;
uniform vec3  uSH[9];         // irradiance, cosine-convolved and divided by pi
uniform vec3  uSHR[9];        // radiance, for the specular ambient

const float PI = 3.14159265359;
#define sat(x) clamp(x, 0.0, 1.0)

float hash12(vec2 p) {
  return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453);
}

vec3 shIrr(vec3 d) {
  return max(vec3(0.0),
      uSH[0] * 0.282095
    + uSH[1] * (0.488603 * d.y) + uSH[2] * (0.488603 * d.z) + uSH[3] * (0.488603 * d.x)
    + uSH[4] * (1.092548 * d.x * d.y) + uSH[5] * (1.092548 * d.y * d.z)
    + uSH[6] * (0.315392 * (3.0 * d.z * d.z - 1.0))
    + uSH[7] * (1.092548 * d.x * d.z) + uSH[8] * (0.546274 * (d.x * d.x - d.y * d.y)));
}

vec3 shRad(vec3 d) {
  return max(vec3(0.0),
      uSHR[0] * 0.282095
    + uSHR[1] * (0.488603 * d.y) + uSHR[2] * (0.488603 * d.z) + uSHR[3] * (0.488603 * d.x)
    + uSHR[4] * (1.092548 * d.x * d.y) + uSHR[5] * (1.092548 * d.y * d.z)
    + uSHR[6] * (0.315392 * (3.0 * d.z * d.z - 1.0))
    + uSHR[7] * (1.092548 * d.x * d.z) + uSHR[8] * (0.546274 * (d.x * d.x - d.y * d.y)));
}

float D_GGX(float ndh, float a) {
  float a2 = a * a;
  float d = ndh * ndh * (a2 - 1.0) + 1.0;
  return a2 / max(PI * d * d, 1e-7);
}

float V_Smith(float ndl, float ndv, float a) {
  float a2 = a * a;
  float gv = ndl * sqrt(ndv * ndv * (1.0 - a2) + a2);
  float gl = ndv * sqrt(ndl * ndl * (1.0 - a2) + a2);
  return 0.5 / max(gv + gl, 1e-6);
}

vec3 F_Schlick(vec3 f0, float u) {
  return f0 + (vec3(1.0) - f0) * pow(1.0 - u, 5.0);
}

// Kajiya-Kay hair highlight: the strand is a cylinder, so the highlight depends
// on the angle between the tangent and the half vector, not on the normal.
// Returns sin(T,H)^2, which the caller raises to the lobe exponent.
float kajiyaKay(vec3 T, vec3 N, vec3 H, float shift) {
  vec3 Ts = normalize(T + N * shift);
  float d = dot(Ts, H);
  return max(0.0, 1.0 - d * d);
}

// 3x3 PCF. The fragment is pushed along its normal first: hair cards and cloth
// folds are single-sided sheets, and a depth bias alone still stripes them.
float shadowAt(vec3 P, vec3 N, float ndl) {
  if (uShadowOn == 0) return 1.0;
  vec4 sc = uShadowMat * vec4(P + N * (uTexelWorld * 2.0), 1.0);
  vec3 q = sc.xyz / sc.w * 0.5 + 0.5;
  if (q.x < 0.0 || q.x > 1.0 || q.y < 0.0 || q.y > 1.0 || q.z > 1.0) return 1.0;
  float bias = 0.0008 + 0.0020 * (1.0 - ndl);
  float lit = 0.0;
  for (int y = -1; y <= 1; ++y) {
    for (int x = -1; x <= 1; ++x) {
      float d = texture(uShadow, q.xy + vec2(float(x), float(y)) * uTexelUV).r;
      lit += (q.z - bias > d) ? 0.0 : 1.0;
    }
  }
  return lit / 9.0;
}

// --- AgX minimal (MIT, (c) 2024 Missing Deadlines / Benjamin Wrensch) --------
vec3 agxContrast(vec3 x) {
  vec3 x2 = x * x;
  vec3 x4 = x2 * x2;
  return + 15.5  * x4 * x2
         - 40.14 * x4 * x
         + 31.96 * x4
         - 6.868 * x2 * x
         + 0.4298 * x2
         + 0.1191 * x
         - 0.00232;
}

vec3 agx(vec3 val) {
  const mat3 inset = mat3(
    0.842479062253094,  0.0423282422610123, 0.0423756549057051,
    0.0784335999999992, 0.878468636469772,  0.0784336,
    0.0792237451477643, 0.0791661274605434, 0.879142973793104);
  const float min_ev = -12.47393;
  const float max_ev = 4.026069;
  val = inset * val;
  val = clamp(log2(max(val, vec3(1e-10))), min_ev, max_ev);
  val = (val - min_ev) / (max_ev - min_ev);
  return agxContrast(val);
}

vec3 agxEotf(vec3 val) {
  const mat3 outset = mat3(
    1.19687900512017,  -0.0528968517574562, -0.0529716355144438,
    -0.0980208811401368, 1.15190312990417,  -0.0980434501171241,
    -0.0990297440797205, -0.0989611768448433, 1.15107367264116);
  val = outset * val;
  return pow(val, vec3(2.2));
}

vec3 agxLook(vec3 val) {
  // Punchy: a little contrast and saturation, because AgX alone is flat on a
  // neutral studio and the owner's reference has more separation.
  val = pow(val, vec3(1.05));
  const vec3 lw = vec3(0.2126, 0.7152, 0.0722);
  float luma = dot(val, lw);
  return luma + 1.08 * (val - luma);
}
// ---------------------------------------------------------------------------

void main() {
  vec3 N = normalize(vN);
  if (!gl_FrontFacing) N = -N;

  vec4 bc = uUseTexture == 1 ? texture(uBase, vUV) : vec4(1.0);
  float alpha = bc.a * uAlphaFactor;
  if (uAlphaMode == 1) {
    // Coverage dithering: a fragment survives in proportion to its own alpha,
    // so a hair card keeps its full width and only the cut edge fades away.
    // The curve is sharpened first: the flyaway sheets ship a mean alpha of
    // 0.16, and keeping exactly that fraction paints a dusty veil.
    float a = smoothstep(0.08, 0.55, alpha);
    if (a < hash12(gl_FragCoord.xy)) discard;
  }

  vec3 albedo = pow(bc.rgb, vec3(2.2)) * uBaseFactor;
  vec4 mr = uUseTexture == 1 ? texture(uRough, vUV) : vec4(1.0);
  float rough = clamp(mr.g * uRoughFactor, 0.045, 1.0);
  float metal = clamp((uHasMR == 1 ? mr.b : 1.0) * uMetalFactor, 0.0, 1.0);
  float ao = uUseTexture == 1 ? texture(uAO, vUV).r : 1.0;

  // Tangent frame from the UV gradient. Kept even without a normal map: hair
  // needs the strand direction, and that is the U (or V) axis of the card.
  vec3 T = vec3(1.0, 0.0, 0.0);
  vec3 B = vec3(0.0, 1.0, 0.0);
  {
    vec3 q1 = dFdx(vP), q2 = dFdy(vP);
    vec2 st1 = dFdx(vUV), st2 = dFdy(vUV);
    float det = st1.x * st2.y - st1.y * st2.x;
    if (abs(det) > 1e-8) {
      T = normalize((q1 * st2.y - q2 * st1.y) / det);
      T = normalize(T - N * dot(N, T));
      B = normalize(cross(N, T)) * sign(det);
      if (uUseTexture == 1 && uHasNormal == 1) {
        vec3 nt = texture(uNormal, vUV).xyz * 2.0 - 1.0;
        N = normalize(mat3(T, B, N) * nt);
      }
    }
  }

  vec3 V = normalize(uEye - vP);
  float ndv = max(dot(N, V), 1e-4);

  if (uStudio == 0) {
    // Flat preview: one light, no shadow, no environment, no display transform
    // — the quick "is the mesh right" view, deliberately plain.
    vec3 L = normalize(uLightDir[0]);
    float ndl = max(dot(N, L), 0.0);
    float spec = pow(max(dot(N, normalize(L + V)), 0.0), 60.0) * 0.06;
    vec3 c = albedo * (0.30 * ao + 0.85 * ndl) + vec3(spec);
    fragColor = vec4(pow(max(c, vec3(0.0)), vec3(1.0 / 2.2)),
                     uAlphaMode == 2 ? alpha : 1.0);
    return;
  }

  vec3 F0 = mix(vec3(0.04), albedo, metal);
  vec3 diffuseColor = albedo * (1.0 - metal);
  float a2 = rough * rough;
  vec3 Lo = vec3(0.0);

  for (int i = 0; i < 3; ++i) {
    vec3 L = normalize(uLightDir[i]);
    float ndl = dot(N, L);
    if (ndl <= 0.0) continue;
    float sh = (i == 0) ? shadowAt(vP, N, ndl) : 1.0;
    if (sh <= 0.002) continue;

    vec3 H = normalize(L + V);
    float ndh = max(dot(N, H), 0.0);
    float vdh = max(dot(V, H), 0.0);
    vec3 F = F_Schlick(F0, vdh);
    vec3 spec = D_GGX(ndh, a2) * V_Smith(ndl, ndv, a2) * F;
    vec3 diff = diffuseColor / PI;

    if (uKind == 1) {
      // Skin: the terminator softens where the surface curves, and the light
      // that travelled under the surface comes back tinted by the skin itself.
      float curv = clamp(length(fwidth(N)) * 6.0, 0.0, 1.0);
      float wrap = mix(0.22, 0.70, curv);
      float ndlw = sat((ndl + wrap) / (1.0 + wrap));
      diff = diffuseColor * (ndlw * 0.88 + diffuseColor * 0.30 * (1.0 - ndlw)) / PI;
    } else if (uKind == 2 && uHairAxis >= 0) {
      // Hair, Kajiya-Kay: two shifted lobes. The tight one is the white
      // reflection of the cuticle, the wide one carries the hair colour.
      // Which UV axis is the strand is not in the GLB, so it is a switch the
      // caller sets — both are rendered for the owner to compare.
      vec3 hairT = (uHairAxis == 1) ? B : T;
      float k1 = kajiyaKay(hairT, N, H, 0.12);
      float k2 = kajiyaKay(hairT, N, H, -0.12);
      spec = vec3(0.90) * pow(k1, 70.0) * 0.38 + albedo * pow(k2, 18.0) * 0.30;
    } else if (uKind == 2) {
      // Hair without anisotropy: a rough dielectric with a wide sheen.
      float sheen = pow(1.0 - vdh, 2.0) * pow(1.0 - rough, 2.0);
      spec = spec * 0.35 + vec3(0.36, 0.34, 0.31) * sheen * 0.55;
    }

    Lo += (diff * ndl + spec * ndl) * uLightColor[i] * sh;
  }

  float ssao = uSsaoOn == 1 ? texture(uSsao, gl_FragCoord.xy / uScreen).r : 1.0;
  vec3 ambDiff = diffuseColor * shIrr(N) * ao * ssao;
  vec3 R = reflect(-V, N);
  vec3 envR = mix(shRad(R), uEnvAvg, rough * rough);
  vec3 ambSpec = envR * F_Schlick(F0, ndv) * ao * ssao * (1.0 - 0.55 * rough);

  vec3 color = Lo + ambDiff + ambSpec;

  color = agx(color * uExposure);
  color = agxLook(color);
  color = agxEotf(color);

  fragColor = vec4(color, uAlphaMode == 2 ? alpha : 1.0);
}
'''

SHADOW_VERT = '''#version 330 core
layout(location = 0) in vec3 aPos;
uniform mat4 uLightMVP;
void main() { gl_Position = uLightMVP * vec4(aPos, 1.0); }
'''
SHADOW_FRAG = '''#version 330 core
out vec4 frag;
void main() { frag = vec4(gl_FragCoord.z, 0.0, 0.0, 1.0); }
'''

LINE_VERT = '''#version 330 core
layout(location = 0) in vec3 aPos;
uniform mat4 uMVP;
void main() { gl_Position = uMVP * vec4(aPos, 1.0); }
'''
LINE_FRAG = '''#version 330 core
uniform vec3 uColor;
out vec4 frag;
void main() { frag = vec4(uColor, 1.0); }
'''

# ---- screen-space ambient occlusion --------------------------------------
# A depth/normal prepass, then a hemisphere-kernel AO pass at half resolution,
# then a box blur. Ambient occlusion from the AO texture alone cannot darken a
# belt against the back or a hand against a jacket; this can.
PREPASS_FRAG = '''#version 330 core
in vec3 vN; in vec3 vP; in vec2 vUV;
uniform mat4 uView;
layout(location = 0) out vec4 oPos;
layout(location = 1) out vec4 oNormal;
void main() {
  oPos = vec4((uView * vec4(vP, 1.0)).xyz, 1.0);
  oNormal = vec4(normalize(vN) * 0.5 + 0.5, 1.0);
}
'''

FULL_VERT = '''#version 330 core
out vec2 vUV;
void main() {
  vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2));
  vUV = p;
  gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
'''

SSAO_FRAG = '''#version 330 core
in vec2 vUV;
out vec4 fragColor;
uniform sampler2D uPosMap;
uniform sampler2D uNormMap;
uniform mat4  uProj;
uniform vec3  uKernel[16];
uniform float uRadius;
uniform float uBias;
uniform float uIntensity;

float hash12(vec2 p) {
  return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453);
}

void main() {
  vec3 P = texture(uPosMap, vUV).xyz;
  vec3 N = normalize(texture(uNormMap, vUV).xyz * 2.0 - 1.0);
  if (texture(uPosMap, vUV).w < 0.5) { fragColor = vec4(1.0); return; }

  // Random rotation around the normal so 16 samples do not turn into bands.
  float a = hash12(vUV * 1024.0) * 6.2831853;
  vec3 rnd = vec3(cos(a), sin(a), 0.0);
  vec3 tang = normalize(rnd - N * dot(rnd, N));
  vec3 bit = cross(N, tang);
  mat3 TBN = mat3(tang, bit, N);

  float occ = 0.0;
  for (int i = 0; i < 16; ++i) {
    vec3 sp = P + TBN * uKernel[i] * uRadius;
    vec4 clip = uProj * vec4(sp, 1.0);
    vec2 suv = clip.xy / clip.w * 0.5 + 0.5;
    if (suv.x < 0.0 || suv.x > 1.0 || suv.y < 0.0 || suv.y > 1.0) continue;
    float sampleZ = texture(uPosMap, suv).z;
    // View space looks down -Z, so a nearer sample has the larger z.
    float range = smoothstep(0.0, 1.0, uRadius / max(abs(P.z - sampleZ), 1e-5));
    if (sampleZ >= sp.z + uBias) occ += range;
  }
  float ao = 1.0 - (occ / 16.0) * uIntensity;
  fragColor = vec4(clamp(ao, 0.0, 1.0));
}
'''

BLUR_FRAG = '''#version 330 core
in vec2 vUV;
out vec4 fragColor;
uniform sampler2D uMap;
uniform vec2 uTexel;
void main() {
  float sum = 0.0;
  for (int y = -2; y <= 2; ++y) {
    for (int x = -2; x <= 2; ++x) {
      sum += texture(uMap, vUV + vec2(float(x), float(y)) * uTexel).r;
    }
  }
  fragColor = vec4(sum / 25.0);
}
'''
# --------------------------------------------------------------------------

SHADOW_SIZE = 2048

# The light rig. Directions point FROM the surface TOWARD the light; the model
# faces +Z, so the key sits front-left-above, the fill front-right, the rim
# behind. Intensities are linear, in the units AgX expects after exposure.
LIGHT_DIRS = ((0.42, 0.58, 0.70), (-0.72, 0.18, 0.42), (-0.10, 0.32, -0.92))
LIGHT_COLORS = ((2.85, 2.80, 2.72), (0.86, 0.91, 1.00), (1.05, 1.08, 1.12))

STUDIO = None


def studio_environment():
    """SH9 of the studio rig: gradient sky plus three soft boxes.

    Returns (irradiance_coeffs, radiance_coeffs, average_radiance). The first set
    is cosine-convolved and divided by pi, so the shader multiplies it by albedo
    directly; the second is plain radiance for the specular ambient.
    """
    global STUDIO
    if STUDIO is not None:
        return STUDIO
    w, h = 128, 64
    theta = (np.arange(h, dtype=np.float64) + 0.5) / h * np.pi
    phi = (np.arange(w, dtype=np.float64) + 0.5) / w * 2.0 * np.pi
    tt, pp = np.meshgrid(theta, phi, indexing='ij')
    d = np.stack([np.sin(tt) * np.cos(pp), np.cos(tt), np.sin(tt) * np.sin(pp)], axis=-1)

    up = d[..., 1]
    lit = np.clip(up, 0.0, 1.0)
    sky = np.stack([0.36 + 0.30 * lit, 0.39 + 0.31 * lit, 0.44 + 0.32 * lit], axis=-1)
    ground = np.array([0.075, 0.068, 0.060])
    env = np.where((up < 0.0)[..., None],
                   ground * (1.0 + 0.5 * np.clip(-up, 0, 1))[..., None], sky)
    for axis, sharp, color in (
            (LIGHT_DIRS[0], 14.0, np.array(LIGHT_COLORS[0]) * 1.55),
            (LIGHT_DIRS[1], 9.0, np.array(LIGHT_COLORS[1]) * 0.85),
            (LIGHT_DIRS[2], 11.0, np.array(LIGHT_COLORS[2]) * 1.10)):
        a = np.asarray(axis, dtype=np.float64)
        a /= np.linalg.norm(a)
        cosang = np.clip(d @ a, -1.0, 1.0)
        lobe = np.exp((cosang - 1.0) * sharp) * (cosang > 0.0)
        env = env + lobe[..., None] * color

    weight = np.sin(tt) * (np.pi / h) * (2.0 * np.pi / w)
    x, y, z = d[..., 0], d[..., 1], d[..., 2]
    basis = np.stack([
        np.full_like(x, 0.282095),
        0.488603 * y, 0.488603 * z, 0.488603 * x,
        1.092548 * x * y, 1.092548 * y * z,
        0.315392 * (3.0 * z * z - 1.0), 1.092548 * x * z,
        0.546274 * (x * x - y * y)], axis=-1)
    radiance = np.einsum('ijk,ijl,ij->lk', env, basis, weight)
    band = np.array([1.0] + [2.0 / 3.0] * 3 + [0.25] * 5)[:, None]
    irradiance = radiance * band
    total = float(weight.sum())
    average = (env * weight[..., None]).sum(axis=(0, 1)) / total
    STUDIO = (irradiance.astype(np.float32), radiance.astype(np.float32),
              average.astype(np.float32))
    return STUDIO


SKIN_TOKENS = {'head', 'arms', 'hand', 'hands', 'neck', 'face', 'skin',
               'torso', 'body', 'playerskin'}


def material_kind(mat_name, mesh_name):
    """Presentation branch for a material, from the game's own naming.

    ``objects/characters/ellie/head:default,<guid>,physical-character.fx`` gives
    the token ``head``. Only an exact token counts, so ``headband`` or
    ``hair-thin`` never lands in the skin branch by accident.
    """
    head = str(mat_name or '').split(':')[0].split(',')[0]
    token = head.rsplit('/', 1)[-1].lower() if head else ''
    low = str(mat_name or '').lower()
    if 'hair' in low or 'strand' in str(mesh_name or '').lower():
        return 'hair'
    if 'eye' in token or 'iris' in token or 'sclera' in token:
        return 'eye'
    if token in SKIN_TOKENS or 'playerskin' in token:
        return 'skin'
    return 'cloth'


def read_scene(path, progress=None, cancel=None, log=None):
    """CPU parsing is a worker job; GPU objects are created only by the UI thread."""
    r = GlbReader(path)
    g = r.g
    records = []
    bounds = []
    missing_images = 0
    parents = {c: i for i, n in enumerate(g.get('nodes', [])) for c in n.get('children', [])}

    def world(i):
        n = g['nodes'][i]
        if 'matrix' in n:
            m = np.array(n['matrix'], dtype=float).reshape(4, 4).T
        else:
            x, y, z, w = n.get('rotation', [0, 0, 0, 1])
            m = np.eye(4)
            m[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]) \
                @ np.diag(n.get('scale', [1, 1, 1]))
            m[:3, 3] = n.get('translation', [0, 0, 0])
        return world(parents[i]) @ m if i in parents else m

    def texture(info):
        nonlocal missing_images
        if not info:
            return None
        im = g['images'][g['textures'][info['index']]['source']]
        if 'bufferView' not in im:
            missing_images += 1
            return None
        v = g['bufferViews'][im['bufferView']]
        o = v.get('byteOffset', 0)
        return r.bin[o:o + v['byteLength']]

    for ni, node in enumerate(g.get('nodes', [])):
        if 'mesh' not in node:
            continue
        m = world(ni)
        mesh = g['meshes'][node['mesh']]
        mesh_name = mesh.get('name') or node.get('name') or f'mesh{ni}'
        for p in mesh['primitives']:
            if cancel and cancel():
                return dict(cancelled=True)
            if p.get('mode', 4) != 4:
                raise ValueError('Preview supports triangles only')
            a = p['attributes']
            pos = r.array(a['POSITION']).astype(float)
            pos = pos @ m[:3, :3].T + m[:3, 3]
            normal = r.array(a['NORMAL']).astype(float) if 'NORMAL' in a else np.tile([0, 1, 0], (len(pos), 1))
            normal = normal @ np.linalg.inv(m[:3, :3])
            normal /= np.maximum(np.linalg.norm(normal, axis=1)[:, None], 1e-12)
            uv = r.array(a['TEXCOORD_0']) if 'TEXCOORD_0' in a else np.zeros((len(pos), 2))
            indices = r.array(p['indices']).astype('<u4').reshape(-1)
            if len(indices) and indices.max() >= len(pos):
                raise ValueError('Preview index outside vertices')
            mat = g.get('materials', [])[p['material']] if 'material' in p else {}
            pbr = mat.get('pbrMetallicRoughness', {})
            mat_name = str(mat.get('name') or '')
            kind = material_kind(mat_name, mesh_name)
            records.append(dict(
                mesh=mesh_name,
                hair=1 if kind == 'hair' else 0,
                kind={'cloth': 0, 'skin': 1, 'hair': 2, 'eye': 3}[kind],
                vertices=np.column_stack((pos, normal, uv))[indices].astype('<f4').tobytes(),
                indices=indices.tobytes(), count=len(indices),
                base=texture(pbr.get('baseColorTexture')),
                rough=texture(pbr.get('metallicRoughnessTexture')),
                ao=texture(mat.get('occlusionTexture')),
                normal=texture(mat.get('normalTexture')),
                factor=pbr.get('baseColorFactor', [1, 1, 1, 1])[:3],
                roughness=pbr.get('roughnessFactor', 1),
                metallic=pbr.get('metallicFactor', 1),
                has_mr=1 if pbr.get('metallicRoughnessTexture') else 0,
                alpha=mat.get('alphaMode', 'OPAQUE'),
                alpha_factor=pbr.get('baseColorFactor', [1, 1, 1, 1])[3]))
            bounds.extend((pos.min(axis=0), pos.max(axis=0)))

    # Bone segments: joint -> nearest joint ancestor, in world space.
    bones = []
    for skin in g.get('skins', []):
        joints = skin.get('joints', [])
        jset = set(joints)
        for j in joints:
            p = parents.get(j)
            while p is not None and p not in jset:
                p = parents.get(p)
            if p is None:
                continue
            a = world(j)[:3, 3]
            b = world(p)[:3, 3]
            bones.append((float(a[0]), float(a[1]), float(a[2]),
                          float(b[0]), float(b[1]), float(b[2])))

    if not bounds:
        raise ValueError('This GLB has no mesh (skeleton-only resource)')
    points = np.asarray(bounds)
    lo = points.min(axis=0)
    hi = points.max(axis=0)
    return dict(records=records, bones=bones, missing_images=missing_images,
                center=((lo + hi) * .5).tolist(),
                radius=float(np.linalg.norm(hi - lo) * .5))


class Canvas(QOpenGLWidget):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.records = []
        self.pending = None
        self.gl = None
        self.prog = None
        self.shadow_prog = None
        self.line_prog = None
        self.bones = []
        self.bone_vao = None
        self.bone_vbo = None
        self.shadow_fbo = None
        self.gbuf = None
        self.ssao_fbo = None
        self.blur_fbo = None
        self.empty_vao = None
        self.prepass_prog = None
        self.ssao_prog = None
        self.blur_prog = None
        self.kernel = None
        self.ssao_on = True
        self.show_textures = True
        self.show_bones = False
        self.studio = True
        self.hair_axis = -1      # -1 sheen (owner's choice), 0 strand along U, 1 along V
        self.clear_requested = False
        self.hidden = set()
        fmt = QSurfaceFormat()
        fmt.setVersion(3, 3)
        fmt.setProfile(QSurfaceFormat.CoreProfile)
        fmt.setDepthBufferSize(24)
        fmt.setSamples(4)
        self.setFormat(fmt)
        self.setMinimumHeight(220)
        self.center = QVector3D()
        self.radius = 1.
        self.distance = 3.
        self.yaw = 0.
        self.pitch = 0.
        self.pan = QVector3D()
        self.last = None
        self._uniforms = {}
        self.setFocusPolicy(Qt.StrongFocus)

    # ------------------------------------------------------------- helpers
    def _loc(self, name, program=None):
        key = (id(program) if program else 0, name)
        if key not in self._uniforms:
            self._uniforms[key] = (program or self.prog).uniformLocation(name)
        return self._uniforms[key]

    def _link(self, vert, frag):
        program = QOpenGLShaderProgram(self)
        for kind, source in ((QOpenGLShader.Vertex, vert), (QOpenGLShader.Fragment, frag)):
            if not program.addShaderFromSourceCode(kind, source):
                raise RuntimeError(program.log())
        for i, name in enumerate(('aPos', 'aNormal', 'aUV')):
            program.bindAttributeLocation(name, i)
        if not program.link():
            raise RuntimeError(program.log())
        return program

    # --------------------------------------------------------------- input
    def keyPressEvent(self, e):
        key = e.key()
        if key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            self.yaw += -4.0 if key == Qt.Key_Left else 4.0 if key == Qt.Key_Right else 0.0
            self.pitch = max(-89.0, min(89.0, self.pitch
                                        + (4.0 if key == Qt.Key_Up else -4.0)))
        elif key in (Qt.Key_Plus, Qt.Key_Equal):
            self.zoom(120)
        elif key in (Qt.Key_Minus, Qt.Key_Underscore):
            self.zoom(-120)
        elif key in (Qt.Key_R, Qt.Key_Home):
            self.reset_view()
        else:
            super().keyPressEvent(e)
            return
        e.accept()
        self.update()

    # ----------------------------------------------------------- lifecycle
    def initializeGL(self):
        try:
            profile = QOpenGLVersionProfile()
            profile.setVersion(3, 3)
            profile.setProfile(QSurfaceFormat.CoreProfile)
            gl = QOpenGLVersionFunctionsFactory.get(profile, self.context())
            if gl is None:
                raise RuntimeError('OpenGL 3.3 core is not available on this driver')
            gl.initializeOpenGLFunctions()
            self.gl = gl
            self.prog = self._link(VERT, FRAG)
            self.shadow_prog = self._link(SHADOW_VERT, SHADOW_FRAG)
            self.line_prog = self._link(LINE_VERT, LINE_FRAG)
            self.prepass_prog = self._link(VERT, PREPASS_FRAG)
            self.ssao_prog = self._link(FULL_VERT, SSAO_FRAG)
            self.blur_prog = self._link(FULL_VERT, BLUR_FRAG)
            self.empty_vao = QOpenGLVertexArrayObject(self)
            self.empty_vao.create()
            rng = np.random.default_rng(7)
            k = rng.normal(size=(16, 3))
            k[:, 2] = np.abs(k[:, 2])
            k /= np.maximum(np.linalg.norm(k, axis=1)[:, None], 1e-6)
            k *= np.linspace(0.12, 1.0, 16)[:, None]
            self.kernel = k.astype(np.float32)

            fmt = QOpenGLFramebufferObjectFormat()
            fmt.setInternalTextureFormat(0x822E)          # GL_R32F
            fmt.setAttachment(QOpenGLFramebufferObject.CombinedDepthStencil)
            self.shadow_fbo = QOpenGLFramebufferObject(SHADOW_SIZE, SHADOW_SIZE, fmt)
            if not self.shadow_fbo.isValid():
                raise RuntimeError('shadow map framebuffer is incomplete')
            gl.glBindTexture(0x0DE1, self.shadow_fbo.texture())
            gl.glTexParameteri(0x0DE1, 0x2801, 0x2600)    # MIN NEAREST
            gl.glTexParameteri(0x0DE1, 0x2800, 0x2600)    # MAG NEAREST
            gl.glTexParameteri(0x0DE1, 0x2802, 0x812F)    # WRAP_S CLAMP_TO_EDGE
            gl.glTexParameteri(0x0DE1, 0x2803, 0x812F)    # WRAP_T CLAMP_TO_EDGE
            gl.glBindTexture(0x0DE1, 0)
            gl.glEnable(0x0B71)                           # GL_DEPTH_TEST
            gl.glDisable(0x0B44)                          # GL_CULL_FACE

            self.context().aboutToBeDestroyed.connect(self.cleanup, Qt.DirectConnection)
            actual = self.context().format()
            self.owner.status.update(ready=True,
                                     opengl=f'{actual.majorVersion()}.{actual.minorVersion()}')
        except Exception as ex:
            self.owner.failed(str(ex))

    def clear_records(self):
        for r in self.records:
            if r.get('vao') is not None:
                r['vao'].destroy()
            r['vbo'].destroy()
            for t in r['textures']:
                t.destroy()
        self.records = []
        if self.bone_vbo is not None:
            self.bone_vao.destroy()
            self.bone_vbo.destroy()
            self.bone_vao = None
            self.bone_vbo = None

    def cleanup(self):
        self.makeCurrent()
        self.clear_records()
        self.prog = None
        self.shadow_prog = None
        self.line_prog = None
        self.prepass_prog = None
        self.ssao_prog = None
        self.blur_prog = None
        self.doneCurrent()

    def upload(self):
        data = self.pending
        self.pending = None
        self.clear_records()
        gl = self.gl
        for cpu in data['records']:
            r = dict(cpu)
            r['vbo'] = QOpenGLBuffer(QOpenGLBuffer.VertexBuffer)
            r['vbo'].create()
            r['vao'] = QOpenGLVertexArrayObject(self)
            r['vao'].create()
            r['vao'].bind()
            r['vbo'].bind()
            r['vbo'].allocate(cpu['vertices'], len(cpu['vertices']))
            # Qt's wrapper instead of raw glVertexAttribPointer: PySide6 rejects
            # the raw call's argument values even though the signature matches.
            self.prog.bind()
            for i, (offset, count) in enumerate(((0, 3), (12, 3), (24, 2))):
                self.prog.enableAttributeArray(i)
                self.prog.setAttributeBuffer(i, 0x1406, offset, count, 32)
            self.prog.release()
            r['vao'].release()
            r['vbo'].release()
            r['textures'] = []
            for key in ('base', 'rough', 'ao', 'normal'):
                im = QImage.fromData(cpu[key]) if cpu[key] else QImage(1, 1, QImage.Format_RGBA8888)
                if not cpu[key]:
                    im.fill(Qt.white)
                if im.isNull():
                    raise ValueError('Embedded PNG cannot be read')
                tex = QOpenGLTexture(im)
                tex.setMinMagFilters(QOpenGLTexture.Linear, QOpenGLTexture.Linear)
                tex.setWrapMode(QOpenGLTexture.Repeat)
                r['textures'].append(tex)
            self.records.append(r)
        self.bones = data.get('bones') or []
        if self.bones:
            raw = np.asarray(self.bones, dtype='<f4').reshape(-1)
            self.bone_vbo = QOpenGLBuffer(QOpenGLBuffer.VertexBuffer)
            self.bone_vbo.create()
            self.bone_vao = QOpenGLVertexArrayObject(self)
            self.bone_vao.create()
            self.bone_vao.bind()
            self.bone_vbo.bind()
            self.bone_vbo.allocate(raw.tobytes(), raw.nbytes)
            self.line_prog.bind()
            self.line_prog.enableAttributeArray(0)
            self.line_prog.setAttributeBuffer(0, 0x1406, 0, 3, 12)
            self.line_prog.release()
            self.bone_vao.release()
            self.bone_vbo.release()
        self.center = QVector3D(*data['center'])
        self.radius = max(data['radius'], .001)
        self.reset_view()
        self.owner.status.update(loaded=True, meshes=len(self.records),
                                 triangles=sum(r['count'] // 3 for r in self.records),
                                 bones=len(self.bones),
                                 textured=sum(1 for r in self.records if r['base']),
                                 missing_images=data.get('missing_images', 0))
        self.owner.describe()

    def set_textures(self, on):
        self.show_textures = bool(on)
        self.update()

    def set_studio(self, on):
        self.studio = bool(on)
        self.update()

    def set_bones(self, on):
        self.show_bones = bool(on)
        self.update()

    def set_hair_axis(self, axis):
        """Which UV axis is the strand direction for Kajiya-Kay (-1 = off)."""
        self.hair_axis = int(axis)
        self.update()

    def set_filter(self, names):
        """Show only the meshes whose name starts with one of the given prefixes."""
        names = {n for n in (names or []) if n}
        self.hidden = set()
        if names:
            for r in self.records:
                if not any(r['mesh'].startswith(n) or n in r['mesh'] for n in names):
                    self.hidden.add(r['mesh'])
        self.update()

    def reset_view(self):
        self.distance = self.radius * 3.
        self.yaw = 0.
        self.pitch = 0.
        self.pan = QVector3D()
        self.update()

    # -------------------------------------------------------------- drawing
    def _view_matrices(self):
        yaw = math.radians(self.yaw)
        pitch = math.radians(self.pitch)
        target = self.center + self.pan
        eye = target + QVector3D(math.sin(yaw) * math.cos(pitch), math.sin(pitch),
                                 math.cos(yaw) * math.cos(pitch)) * self.distance
        view = QMatrix4x4()
        view.lookAt(eye, target, QVector3D(0, 1, 0))
        projection = QMatrix4x4()
        projection.perspective(45., max(1, self.width()) / max(1, self.height()),
                               self.radius * .005, self.radius * 100)
        return eye, view, projection

    def _shadow_matrix(self):
        key = np.asarray(LIGHT_DIRS[0], dtype=float)
        key /= np.linalg.norm(key)
        center = np.array([self.center.x(), self.center.y(), self.center.z()])
        radius = self.radius
        dist = radius * 2.2
        eye = center + key * dist
        up = np.array([0.0, 1.0, 0.0]) if abs(key[1]) < 0.95 else np.array([0.0, 0.0, 1.0])
        f = -key
        s = np.cross(f, up)
        s /= np.linalg.norm(s)
        u = np.cross(s, f)
        m = np.eye(4)
        m[0, :3], m[1, :3], m[2, :3] = s, u, -f
        m[:3, 3] = [-float(s @ eye), -float(u @ eye), float(f @ eye)]
        view = QMatrix4x4(*[float(v) for v in m.flatten()])
        ortho = QMatrix4x4()
        half = radius * 1.06
        ortho.ortho(-half, half, -half, half, 0.01 * dist, 4.0 * dist)
        return ortho * view

    def _draw_records(self, skip_blend=False):
        gl = self.gl
        for r in self.records:
            if r['mesh'] in self.hidden:
                continue
            if skip_blend and r['alpha'] == 'BLEND':
                continue
            r['vao'].bind()
            gl.glDrawArrays(0x0004, 0, r['count'])
            r['vao'].release()

    def _ensure_targets(self, width, height):
        """G-buffer and half-resolution AO targets, rebuilt when the canvas resizes."""
        if self.gbuf is not None and self.gbuf.width() == width and self.gbuf.height() == height:
            return
        self.gbuf = self.ssao_fbo = self.blur_fbo = None
        fmt = QOpenGLFramebufferObjectFormat()
        fmt.setInternalTextureFormat(0x881A)          # GL_RGBA16F: view position
        fmt.setAttachment(QOpenGLFramebufferObject.CombinedDepthStencil)
        g = QOpenGLFramebufferObject(width, height, fmt)
        g.addColorAttachment(width, height, 0x8058)   # GL_RGBA8: view normal
        if not g.isValid():
            raise RuntimeError('G-buffer framebuffer is incomplete')
        half = QOpenGLFramebufferObjectFormat()
        half.setInternalTextureFormat(0x8229)         # GL_R8
        hw, hh = max(1, width // 2), max(1, height // 2)
        self.gbuf = g
        self.ssao_fbo = QOpenGLFramebufferObject(hw, hh, half)
        self.blur_fbo = QOpenGLFramebufferObject(hw, hh, half)
        self._ssao_size = (hw, hh)

    def _fullscreen(self):
        self.empty_vao.bind()
        self.gl.glDrawArrays(0x0004, 0, 3)
        self.empty_vao.release()

    def paintGL(self):
        if not self.prog or not self.owner.status.get('ready'):
            return
        try:
            gl = self.gl
            if self.clear_requested:
                self.clear_requested = False
                self.clear_records()
                return
            if self.pending:
                self.upload()
            if not self.records:
                return
            dpr = self.devicePixelRatioF()
            width = max(1, int(self.width() * dpr))
            height = max(1, int(self.height() * dpr))
            eye, view, projection = self._view_matrices()
            mvp = projection * view
            shadow_matrix = self._shadow_matrix()
            use_shadow = 1 if self.studio else 0

            # ---- shadow pass (key light only; the colour attachment carries z)
            if use_shadow:
                self.shadow_fbo.bind()
                gl.glViewport(0, 0, SHADOW_SIZE, SHADOW_SIZE)
                gl.glClearColor(1.0, 1.0, 1.0, 1.0)
                gl.glClear(0x4000 | 0x0100)
                sp = self.shadow_prog
                sp.bind()
                gl.glUniformMatrix4fv(self._loc('uLightMVP', sp), 1, False,
                                      shadow_matrix.data())
                self._draw_records(skip_blend=True)
                sp.release()
                self.shadow_fbo.release()

            # ---- ambient occlusion: prepass, AO, blur
            use_ssao = 1 if (self.studio and self.ssao_on) else 0
            if use_ssao:
                self._ensure_targets(width, height)
                self.gbuf.bind()
                gl.glViewport(0, 0, width, height)
                gl.glClearColor(0.0, 0.0, 0.0, 0.0)
                gl.glClear(0x4000 | 0x0100)
                pp = self.prepass_prog
                pp.bind()
                gl.glUniformMatrix4fv(self._loc('uMVP', pp), 1, False, mvp.data())
                gl.glUniformMatrix4fv(self._loc('uView', pp), 1, False, view.data())
                self._draw_records(skip_blend=True)
                pp.release()
                self.gbuf.release()

                hw, hh = self._ssao_size
                texs = self.gbuf.textures()
                gl.glActiveTexture(0x84C0)
                gl.glBindTexture(0x0DE1, texs[0])
                gl.glActiveTexture(0x84C1)
                gl.glBindTexture(0x0DE1, texs[1])
                gl.glActiveTexture(0x84C0)
                self.ssao_fbo.bind()
                gl.glViewport(0, 0, hw, hh)
                gl.glClearColor(1.0, 1.0, 1.0, 1.0)
                gl.glClear(0x4000)
                sp = self.ssao_prog
                sp.bind()
                gl.glUniform1i(self._loc('uPosMap', sp), 0)
                gl.glUniform1i(self._loc('uNormMap', sp), 1)
                gl.glUniformMatrix4fv(self._loc('uProj', sp), 1, False, projection.data())
                kbase = self._loc('uKernel', sp)
                for i in range(16):
                    gl.glUniform3f(kbase + i, float(self.kernel[i][0]),
                                   float(self.kernel[i][1]), float(self.kernel[i][2]))
                gl.glUniform1f(self._loc('uRadius', sp), self.radius * 0.038)
                gl.glUniform1f(self._loc('uBias', sp), self.radius * 0.0008)
                gl.glUniform1f(self._loc('uIntensity', sp), 2.10)
                self._fullscreen()
                sp.release()
                self.ssao_fbo.release()

                gl.glActiveTexture(0x84C0)
                gl.glBindTexture(0x0DE1, self.ssao_fbo.texture())
                self.blur_fbo.bind()
                gl.glViewport(0, 0, hw, hh)
                gl.glClearColor(1.0, 1.0, 1.0, 1.0)
                gl.glClear(0x4000)
                bp = self.blur_prog
                bp.bind()
                gl.glUniform1i(self._loc('uMap', bp), 0)
                gl.glUniform2f(self._loc('uTexel', bp), 1.0 / hw, 1.0 / hh)
                self._fullscreen()
                bp.release()
                self.blur_fbo.release()
                gl.glActiveTexture(0x84C0)
                gl.glBindTexture(0x0DE1, 0)

            # ---- main pass
            gl.glViewport(0, 0, width, height)
            gl.glClearColor(0.055, 0.060, 0.070, 1.0)
            gl.glClear(0x4000 | 0x0100)
            gl.glEnable(0x0B71)
            gl.glDisable(0x0BE2)

            p = self.prog
            p.bind()
            gl.glUniformMatrix4fv(self._loc('uMVP'), 1, False, mvp.data())
            gl.glUniform3f(self._loc('uEye'), eye.x(), eye.y(), eye.z())
            gl.glUniform1i(self._loc('uUseTexture'), 1 if self.show_textures else 0)
            gl.glUniform1i(self._loc('uStudio'), 1 if self.studio else 0)
            gl.glUniform1i(self._loc('uShadowOn'), use_shadow)
            gl.glUniform1i(self._loc('uHairAxis'), int(self.hair_axis))
            gl.glUniform1f(self._loc('uTexelUV'), 1.0 / SHADOW_SIZE)
            gl.glUniform1f(self._loc('uTexelWorld'), 2.0 * self.radius * 1.06 / SHADOW_SIZE)
            gl.glUniform1f(self._loc('uExposure'), 2.2)
            gl.glUniformMatrix4fv(self._loc('uShadowMat'), 1, False, shadow_matrix.data())

            irr, rad, avg = studio_environment()
            for i in range(9):
                gl.glUniform3f(self._loc('uSH') + i,
                               float(irr[i][0]), float(irr[i][1]), float(irr[i][2]))
                gl.glUniform3f(self._loc('uSHR') + i,
                               float(rad[i][0]), float(rad[i][1]), float(rad[i][2]))
            gl.glUniform3f(self._loc('uEnvAvg'), float(avg[0]), float(avg[1]), float(avg[2]))
            for i in range(3):
                gl.glUniform3f(self._loc('uLightDir') + i, *[float(v) for v in LIGHT_DIRS[i]])
                gl.glUniform3f(self._loc('uLightColor') + i, *[float(v) for v in LIGHT_COLORS[i]])

            gl.glUniform1i(self._loc('uBase'), 0)
            gl.glUniform1i(self._loc('uRough'), 1)
            gl.glUniform1i(self._loc('uAO'), 2)
            gl.glUniform1i(self._loc('uNormal'), 3)
            gl.glUniform1i(self._loc('uShadow'), 4)
            gl.glUniform1i(self._loc('uSsao'), 5)
            gl.glUniform1i(self._loc('uSsaoOn'), use_ssao)
            gl.glUniform2f(self._loc('uScreen'), float(width), float(height))

            for r in sorted(self.records, key=lambda x: x['alpha'] == 'BLEND'):
                if r['mesh'] in self.hidden:
                    continue
                gl.glUniform1i(self._loc('uAlphaMode'),
                               {'OPAQUE': 0, 'MASK': 1, 'BLEND': 2}[r['alpha']])
                gl.glUniform1f(self._loc('uAlphaFactor'), float(r['alpha_factor']))
                gl.glUniform1i(self._loc('uKind'), int(r.get('kind', 0)))
                gl.glUniform3f(self._loc('uBaseFactor'), *[float(c) for c in r['factor'][:3]])
                gl.glUniform1f(self._loc('uRoughFactor'), float(r['roughness']))
                gl.glUniform1f(self._loc('uMetalFactor'), float(r.get('metallic', 1.0)))
                gl.glUniform1i(self._loc('uHasMR'), int(r.get('has_mr', 0)))
                gl.glUniform1i(self._loc('uHasNormal'),
                               int(bool(r['normal']) and self.show_textures))
                if r['alpha'] == 'BLEND':
                    gl.glEnable(0x0BE2)
                    gl.glBlendFunc(0x0302, 0x0303)
                else:
                    gl.glDisable(0x0BE2)
                for i, tex in enumerate(r['textures']):
                    tex.bind(i)
                gl.glActiveTexture(0x84C4)                 # GL_TEXTURE4
                gl.glBindTexture(0x0DE1, self.shadow_fbo.texture())
                if use_ssao:
                    gl.glActiveTexture(0x84C5)             # GL_TEXTURE5
                    gl.glBindTexture(0x0DE1, self.blur_fbo.texture())
                gl.glActiveTexture(0x84C0)
                r['vao'].bind()
                gl.glDrawArrays(0x0004, 0, r['count'])
                r['vao'].release()
            gl.glDisable(0x0BE2)
            p.release()

            if self.show_bones and self.bones and self.bone_vao is not None:
                gl.glDisable(0x0B71)
                lp = self.line_prog
                lp.bind()
                gl.glUniformMatrix4fv(self._loc('uMVP', lp), 1, False, mvp.data())
                gl.glUniform3f(self._loc('uColor', lp), 0.95, 0.72, 0.25)
                self.bone_vao.bind()
                gl.glDrawArrays(0x0001, 0, len(self.bones) * 2)
                self.bone_vao.release()
                lp.release()
                gl.glEnable(0x0B71)
            self.owner.status['frames'] = self.owner.status.get('frames', 0) + 1
        except Exception as ex:
            self.owner.failed(str(ex))

    # ---------------------------------------------------------------- mouse
    def mousePressEvent(self, e):
        self.last = e.position()
        self.setFocus()

    def mouseMoveEvent(self, e):
        if self.last is None:
            return
        d = e.position() - self.last
        self.last = e.position()
        pan = bool(e.buttons() & Qt.MiddleButton) or bool(e.modifiers() & Qt.ShiftModifier)
        if pan:
            yaw = math.radians(self.yaw)
            scale = self.distance / max(1, self.height())
            self.pan += QVector3D(-d.x() * math.cos(yaw), d.y(), d.x() * math.sin(yaw)) * scale
        elif e.buttons() & Qt.LeftButton:
            # Drag right turns the model right (the camera orbits the other way).
            self.yaw -= d.x() * .5
            self.pitch = max(-89, min(89, self.pitch - d.y() * .5))
        elif e.buttons() & Qt.RightButton:
            yaw = math.radians(self.yaw)
            scale = self.distance / max(1, self.height())
            self.pan += QVector3D(-d.x() * math.cos(yaw), d.y(), d.x() * math.sin(yaw)) * scale
        self.update()

    def zoom(self, delta_y):
        """Zoom by wheel-like delta; shared by the wheel and the +/- keys."""
        self.distance = max(self.radius * .1, min(self.radius * 50,
                                                  self.distance * math.exp(-delta_y / 1000)))
        self.update()

    def wheelEvent(self, e):
        self.zoom(e.angleDelta().y())
        e.accept()

    def mouseDoubleClickEvent(self, e):
        self.reset_view()


class ModelViewer(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.status = {'ready': False, 'loaded': False}
        self.jobs = {}
        self.latest = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.canvas = Canvas(self)
        self.label = QLabel('Offline 3D · Loading…')
        self.label.setWordWrap(True)
        self.label.setObjectName('hint')
        self.loading = QProgressBar()
        self.loading.setRange(0, 0)
        self.loading.setTextVisible(True)
        self.loading.setFormat('loading the model…')
        self.loading.setMaximumHeight(12)
        self.loading.setVisible(False)
        layout.addWidget(self.canvas, 1)
        layout.addWidget(self.loading)
        layout.addWidget(self.label)

    def describe(self):
        self.loading.setVisible(False)
        st = self.status
        extra = ''
        if st.get('meshes') and not st.get('textured'):
            extra += ' · no textures in this GLB (flat materials)'
        if st.get('bones'):
            extra += f" · {st['bones']} bones"
        if st.get('missing_images'):
            extra += f" · {st['missing_images']} texture(s) not embedded"
        self.label.setText(f"{st.get('meshes', 0)} meshes · LMB rotate · MMB/Shift pan · "
                           f"wheel zoom · double-click reset{extra}")

    def failed(self, error):
        self.status.update(error=error, ready=False)
        self.loading.setVisible(False)
        self.label.setText('3D unavailable: ' + error)

    def load_glb(self, path):
        for j in self.jobs.values():
            j.cancel()
        self.status['loaded'] = False
        self.label.setText('Preparing model…')
        self.loading.setVisible(True)
        self.canvas.clear_requested = True
        self.canvas.update()
        j = Job(read_scene, path)
        self.latest = j.job_id
        self.jobs[j.job_id] = j
        j.signals.finished.connect(self.loaded, Qt.QueuedConnection)
        j.start()

    @Slot(dict)
    def loaded(self, result):
        self.jobs.pop(result.get('job_id'), None)
        if result.get('job_id') != self.latest or result.get('cancelled'):
            return
        if result.get('errors'):
            self.failed(result['errors'][0])
            return
        self.canvas.pending = result
        self.canvas.update()

    def set_textures(self, on):
        self.canvas.set_textures(on)

    def set_studio(self, on):
        self.canvas.set_studio(on)

    def set_bones(self, on):
        self.canvas.set_bones(on)

    def set_filter(self, names):
        self.canvas.set_filter(names)

    def reset_view(self):
        self.canvas.reset_view()

    def busy(self):
        return bool(self.jobs)

    def shutdown(self):
        for j in self.jobs.values():
            j.cancel()
