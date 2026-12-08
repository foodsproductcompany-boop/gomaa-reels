import React, { useEffect, useMemo, useState } from "react";
import { AbsoluteFill, Audio, continueRender, delayRender, staticFile, useCurrentFrame, interpolate, Easing } from "remotion";
import { ThreeCanvas } from "@remotion/three";
import { useThree } from "@react-three/fiber";
import * as THREE from "three";
import TL from "./timeline.json";

type Scene = (typeof TL.scenes)[number];
const FPS = TL.fps;
const W = 1080, H = 1920;
const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
const easeBack = (t: number) => { t = clamp01(t); const c1 = 1.70158, c3 = c1 + 1; return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2; };
const smooth = (t: number) => { t = clamp01(t); return t * t * (3 - 2 * t); };
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
const V = (a: number[], b: number[], t: number) => a.map((x, i) => lerp(x, b[i], t)) as [number, number, number];

export function sceneAt(f: number) {
  let i = 0;
  while (i < TL.scenes.length - 1 && f >= TL.scenes[i + 1].start) i++;
  return i;
}

// ---------- textures ----------
const texCache: Record<string, THREE.Texture> = {};
function useAllTextures() {
  const [ready, setReady] = useState(false);
  const [handle] = useState(() => delayRender("textures"));
  useEffect(() => {
    const names = Object.keys(TL.sizes).filter((k) => k.startsWith("prop_"))
      .concat(Object.values(TL.labels).map((l: any) => l[0]));
    const loader = new THREE.TextureLoader();
    Promise.all(names.map((n) => loader.loadAsync(staticFile(`sprites/${n}.png`)).then((t) => {
      t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; texCache[n] = t;
    }))).then(() => { setReady(true); continueRender(handle); });
  }, [handle]);
  return ready;
}

const _cache: Record<string, any> = {};
const cached = <T,>(k: string, mk: () => T): T => (_cache[k] ??= mk());
let _seed = 7; const rnd = () => { _seed = (_seed * 16807) % 2147483647; return _seed / 2147483647; };
// gradient sky texture
function gradTex(stops: [number, string][]) {
  const c = document.createElement("canvas"); c.width = 4; c.height = 256;
  const g = c.getContext("2d")!; const gr = g.createLinearGradient(0, 0, 0, 256);
  stops.forEach(([o, col]) => gr.addColorStop(o, col)); g.fillStyle = gr; g.fillRect(0, 0, 4, 256);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}

// ---------- paper card (2D cutout standing in 3D, casts a shadow) ----------
const Card: React.FC<{ name: string; pos: [number, number, number]; h: number; k?: number; yaw?: number; tilt?: number; shadow?: boolean }> =
  ({ name, pos, h, k = 1, yaw = 0, tilt = 0, shadow = true }) => {
    const tex = texCache[name];
    const depth = useMemo(() => tex ? new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking, map: tex, alphaTest: 0.5 }) : undefined, [tex]);
    if (!tex || k <= 0.001) return null;
    const img = tex.image as HTMLImageElement; const w = h * img.width / img.height;
    return (
      <group position={pos} rotation={[0, yaw, tilt]} scale={[k, k, k]}>
        <mesh position={[0, h / 2, 0]} castShadow={shadow} customDepthMaterial={depth}>
          <planeGeometry args={[w, h]} />
          <meshStandardMaterial map={tex} transparent alphaTest={0.5} side={THREE.DoubleSide} roughness={0.85} />
        </mesh>
      </group>
    );
  };

const Box: React.FC<{ p: [number, number, number]; s: [number, number, number]; c: string; r?: number; shadow?: boolean }> = ({ p, s, c, r = 0, shadow = true }) => (
  <mesh position={p} rotation={[0, r, 0]} castShadow={shadow} receiveShadow>
    <boxGeometry args={s} /><meshStandardMaterial color={c} roughness={0.9} />
  </mesh>
);

const Palm: React.FC<{ p: [number, number, number]; h?: number; sway: number }> = ({ p, h = 4, sway }) => (
  <group position={p} rotation={[0, 0, sway * 0.03]}>
    <mesh position={[0, h / 2, 0]} castShadow><cylinderGeometry args={[0.09, 0.15, h, 8]} /><meshStandardMaterial color="#8a6238" roughness={1} /></mesh>
    {[0, 1, 2, 3, 4, 5, 6].map((i) => (
      <mesh key={i} position={[0, h, 0]} rotation={[0.9 + 0.15 * Math.sin(sway + i), (i / 7) * Math.PI * 2, 0]} castShadow>
        <coneGeometry args={[0.28, 1.9, 4]} /><meshStandardMaterial color={i % 2 ? "#3d8a44" : "#2f7a3a"} roughness={0.8} />
      </mesh>
    ))}
  </group>
);

const House: React.FC<{ p: [number, number, number]; s: [number, number, number]; c: string }> = ({ p, s, c }) => (
  <group position={p}>
    <Box p={[0, s[1] / 2, 0]} s={s} c={c} />
    {[-0.25, 0.25].map((x, i) => <Box key={i} p={[x * s[0], s[1] * 0.62, s[2] / 2 + 0.01]} s={[s[0] * 0.18, s[1] * 0.22, 0.02]} c="#4a6878" shadow={false} />)}
  </group>
);


// ---------- Uncle Gomaa: original 3D host (galabeya, taqiyah, mustache, slippers) ----------
const SKIN = "#c68a5e", ROBE = "#f3f0e7", INKC = "#1d1612";
type ArmP = [number, number, number]; // [raise around z, forward around x, elbow bend]
const POSES: Record<string, { l: ArmP; r: ArmP }> = {
  down:  { l: [0.12, 0.05, 0.25], r: [0.12, 0.05, 0.25] },
  point: { l: [1.75, -0.55, 0.15], r: [0.12, 0.05, 0.25] },
  raise: { l: [2.55, -0.2, 0.35], r: [2.55, -0.2, 0.35] },
  shrug: { l: [0.85, -0.75, 1.5], r: [0.85, -0.75, 1.5] },
};
const robeGeo = () => cached("robe", () => new THREE.LatheGeometry(
  [[0.0, 1.5], [0.12, 1.49], [0.21, 1.44], [0.27, 1.36], [0.31, 1.2], [0.35, 1.0], [0.345, 0.82], [0.33, 0.55], [0.35, 0.25], [0.38, 0.07], [0.0, 0.07]]
    .map(([r, y]) => new THREE.Vector2(r, y)).reverse(), 40));
const Arm: React.FC<{ side: 1 | -1; p: ArmP }> = ({ side, p }) => (
  <group position={[side * 0.27, 1.37, 0]} rotation={[p[1], 0, side * p[0]]}>
    <mesh position={[0, -0.16, 0]} castShadow><cylinderGeometry args={[0.085, 0.1, 0.34, 14]} /><meshStandardMaterial color={ROBE} roughness={0.95} /></mesh>
    <group position={[0, -0.32, 0]} rotation={[-p[2], 0, 0]}>
      <mesh position={[0, -0.12, 0]} castShadow><cylinderGeometry args={[0.1, 0.085, 0.24, 14]} /><meshStandardMaterial color={ROBE} roughness={0.95} /></mesh>
      <mesh position={[0, -0.29, 0]} castShadow><sphereGeometry args={[0.062, 16, 12]} /><meshStandardMaterial color={SKIN} /></mesh>
    </group>
  </group>
);
const lerpP = (a: ArmP, b: ArmP, t: number): ArmP => [lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t)];
const Host: React.FC<{ f: number; pos: [number, number, number]; yaw?: number; s?: number }> = ({ f, pos, yaw = 0, s = 1 }) => {
  const si = sceneAt(f); const sc = TL.scenes[si]; const fi = f - sc.start; const lt = fi / FPS;
  const [pose, mouthS, blinkS, expr] = TL.frames[f].c.split("_");
  const prevPose = si > 0 ? TL.frames[sc.start - 1].c.split("_")[0] : "down";
  const bt = smooth(fi / 9);
  const tgt = POSES[pose] ?? POSES.down, prv = POSES[prevPose] ?? POSES.down;
  const wob = Math.sin(lt * 6) * 0.05;
  const L = lerpP(prv.l, tgt.l, bt), R = lerpP(prv.r, tgt.r, bt);
  if (pose === "point") L[0] += wob; if (pose === "raise") { L[0] += wob; R[0] -= wob; }
  const mouth = Number(mouthS), blink = blinkS === "1";
  const talk = mouth > 0;
  const breathe = 1 + Math.sin(lt * 3.2) * 0.012;
  const nod = talk ? Math.sin(lt * 9) * 0.05 : Math.sin(lt * 1.7) * 0.02;
  const shock = expr === "shock", smug = expr === "smug", cry = expr === "cry";
  const eyeSY = blink || cry ? 0.12 : smug ? 0.5 : shock ? 1.35 : 1;
  const eyeS = shock ? 1.3 : 1;
  const browY = shock ? 1.82 : smug ? 1.775 : 1.79;
  const mOpen = shock && mouth === 0 ? 0.9 : mouth === 0 ? 0.1 : mouth === 1 ? 0.6 : 1.0;
  const sway = Math.sin(lt * 2.2) * 0.03;
  return (
    <group position={pos} rotation={[0, yaw, sway]} scale={[s, s, s]}>
      {/* slippers */}
      {[-1, 1].map((k) => <mesh key={k} position={[k * 0.11, 0.035, 0.1]} castShadow><boxGeometry args={[0.13, 0.07, 0.28]} /><meshStandardMaterial color="#7a4a26" /></mesh>)}
      <group scale={[breathe, 1, breathe]}>
        <mesh geometry={robeGeo()} castShadow receiveShadow><meshStandardMaterial color={ROBE} roughness={0.95} side={THREE.DoubleSide} /></mesh>
        <mesh position={[0, 1.3, 0.255]} rotation={[0.25, 0, 0]}><boxGeometry args={[0.05, 0.22, 0.01]} /><meshStandardMaterial color="#d9c9a3" /></mesh>
        <mesh position={[0, 0.9, 0.35]}><circleGeometry args={[0.012, 10]} /><meshStandardMaterial color="#c8b48a" /></mesh>
      </group>
      <Arm side={1} p={L} /><Arm side={-1} p={R} />
      <mesh position={[0, 1.5, 0]}><cylinderGeometry args={[0.075, 0.08, 0.1, 12]} /><meshStandardMaterial color={SKIN} /></mesh>
      {/* head */}
      <group position={[0, 1.68, 0]} rotation={[nod, 0, 0]}>
        <group position={[0, -1.68, 0]}>
          <mesh position={[0, 1.68, 0]} castShadow><sphereGeometry args={[0.2, 32, 24]} /><meshStandardMaterial color={SKIN} roughness={0.7} /></mesh>
          <mesh position={[0, 1.6, 0.03]} scale={[1, 0.8, 1]}><sphereGeometry args={[0.185, 24, 16]} /><meshStandardMaterial color={SKIN} roughness={0.7} /></mesh>
          {[-1, 1].map((k) => <mesh key={k} position={[k * 0.2, 1.68, 0]}><sphereGeometry args={[0.045, 12, 10]} /><meshStandardMaterial color={SKIN} /></mesh>)}
          {[-1, 1].map((k) => <mesh key={"h" + k} position={[k * 0.17, 1.74, -0.06]}><sphereGeometry args={[0.06, 12, 10]} /><meshStandardMaterial color="#6d6a66" /></mesh>)}
          {/* taqiyah */}
          <mesh position={[0, 1.71, 0]} scale={[1.04, 0.95, 1.04]}><sphereGeometry args={[0.2, 32, 16, 0, Math.PI * 2, 0, 1.05]} /><meshStandardMaterial color="#fbfaf5" roughness={1} /></mesh>
          {[0.55, 0.75, 0.95].map((th, i) => <mesh key={i} position={[0, 1.71, 0]} scale={[1.05, 0.96, 1.05]}><sphereGeometry args={[0.2, 32, 2, 0, Math.PI * 2, th, 0.02]} /><meshStandardMaterial color="#d8d3c4" /></mesh>)}
          {/* eyes */}
          {[-1, 1].map((k) => <group key={"e" + k} position={[k * 0.075, 1.725, 0.165]} scale={[eyeS, eyeSY, 1]}>
            <mesh scale={[1, 1.15, 0.5]}><sphereGeometry args={[0.042, 16, 12]} /><meshStandardMaterial color={cry || blink ? INKC : "#ffffff"} roughness={0.3} /></mesh>
            {!(cry || blink) && <mesh position={[0, smug ? -0.012 : 0, 0.02]}><sphereGeometry args={[shock ? 0.014 : 0.021, 12, 10]} /><meshStandardMaterial color={INKC} /></mesh>}
          </group>)}
          {[-1, 1].map((k) => <mesh key={"b" + k} position={[k * 0.08, browY, 0.175]} rotation={[0, 0, k * (shock ? -0.25 : smug ? 0 : 0.12)]}><boxGeometry args={[0.08, 0.018, 0.02]} /><meshStandardMaterial color={INKC} /></mesh>)}
          {cry && [-1, 1].map((k) => <mesh key={"t" + k} position={[k * 0.08, 1.64, 0.18]}><capsuleGeometry args={[0.012, 0.1, 4, 8]} /><meshStandardMaterial color="#6fb6f0" /></mesh>)}
          <mesh position={[0, 1.665, 0.205]}><sphereGeometry args={[0.038, 14, 10]} /><meshStandardMaterial color="#b97a50" /></mesh>
          {/* mustache */}
          {[-1, 1].map((k) => <mesh key={"m" + k} position={[k * 0.05, 1.615, 0.222]} rotation={[0, 0, k * -1.35]}><capsuleGeometry args={[0.022, 0.07, 4, 10]} /><meshStandardMaterial color="#2a2420" /></mesh>)}
          {/* mouth */}
          <group position={[0, 1.565, 0.219]} rotation={[-0.25, 0, 0]}>
            <mesh position={[0, -0.02 * mOpen, 0]} scale={[1, Math.max(0.12, mOpen) * 1.25, 1]}><circleGeometry args={[0.058, 24]} /><meshBasicMaterial color="#4a1214" /></mesh>
            {mOpen > 0.3 && <mesh position={[0, -0.045 * mOpen, 0.002]} scale={[1, 0.5 * mOpen, 1]}><circleGeometry args={[0.03, 16]} /><meshBasicMaterial color="#d8606a" /></mesh>}
          </group>
          {[-1, 1].map((k) => <mesh key={"c" + k} position={[k * 0.12, 1.63, 0.15]} scale={[1, 0.6, 0.3]}><sphereGeometry args={[0.035, 10, 8]} /><meshStandardMaterial color="#d8806a" /></mesh>)}
        </group>
      </group>
    </group>);
};

// ---------- camera ----------
const CamRig: React.FC<{ pos: [number, number, number]; look: [number, number, number]; fov: number }> = ({ pos, look, fov }) => {
  const { camera } = useThree();
  camera.position.set(...pos);
  (camera as THREE.PerspectiveCamera).fov = fov;
  (camera as THREE.PerspectiveCamera).aspect = W / H;
  camera.lookAt(new THREE.Vector3(...look));
  camera.updateProjectionMatrix();
  return null;
};

const Lights: React.FC<{ sun?: [number, number, number]; col?: string; amb?: number; sunI?: number; sky?: string; ground?: string }> =
  ({ sun = [4, 7, 5], col = "#fff1dc", amb = 0.75, sunI = 2.4, sky = "#cfe8ff", ground = "#b8a27c" }) => (
    <>
      <hemisphereLight args={[sky, ground, amb]} />
      <directionalLight position={sun} intensity={sunI} color={col} castShadow
        shadow-mapSize-width={2048} shadow-mapSize-height={2048} shadow-bias={-0.0004}
        shadow-camera-left={-8} shadow-camera-right={8} shadow-camera-top={8} shadow-camera-bottom={-8} shadow-radius={4} />
    </>
  );

// ---------- the 3D world for one frame ----------
const World: React.FC<{ f: number }> = ({ f }) => {
  const si = sceneAt(f); const sc = TL.scenes[si] as Scene; const fi = f - sc.start; const lt = fi / FPS;
  const p = fi / Math.max(1, sc.n - 1);
  const st = TL.frames[f];
  const charName = "char_" + st.c;
  const bob = Math.sin(lt * 5.5) * 0.02;
  const squash = 1 + Math.sin(lt * 11) * 0.012;
  const appear = (at: number, d = 0.35) => easeBack((lt - at * sc.vdur) / d);
  // shock shake
  let shake: [number, number, number] = [0, 0, 0];
  if (st.c.endsWith("shock")) {
    const ts = sc.add ? lt - (sc.add_at ?? 0) * sc.vdur : lt - 0.2 * sc.vdur;
    const a = 0.05 * Math.exp(-Math.max(ts, 0) * 4);
    shake = [Math.sin(lt * 70) * a, Math.cos(lt * 55) * a, 0];
  }
  const add3 = (a: number[], b: number[]) => a.map((x, i) => x + b[i]) as [number, number, number];
  const e = smooth(p);
  const CH = 1.7;
  const label = (txt: string | null, pos: [number, number, number], k: number, h = 0.22) => {
    if (!txt) return null; const l = (TL.labels as any)[txt]; if (!l) return null;
    return <Card name={l[0]} pos={pos} h={h} k={k} shadow={false} />;
  };
  const fov = 56;

  if (sc.bg === "kitchen") {
    const sky = cached("skyK", () => gradTex([[0, "#8ccaf2"], [1, "#e3f3fb"]]));
    const props = sc.props; const n = props.length;
    const hook = sc.id === "hook";
    const cam0: [number, number, number] = hook ? [0, 1.55, 5.2] : [-0.5, 1.5, 4.4];
    const cam1: [number, number, number] = hook ? [0.1, 1.35, 3.9] : [0.4, 1.35, 4.0];
    return (<>
      <CamRig pos={add3(V(cam0, cam1, e), shake)} look={[0, 1.05, 0]} fov={fov} />
      <color attach="background" args={["#f1d6aa"]} />
      <Lights sun={[-3, 5, 6]} col="#ffe9c8" sunI={2.1} amb={0.9} />
      {/* back wall + tiles + window */}
      <Box p={[0, 2, -1.2]} s={[9, 4.2, 0.2]} c="#efcf9b" />
      {Array.from({ length: 7 * 3 }).map((_, i) => { const r = Math.floor(i / 7), c = i % 7;
        return <Box key={i} p={[-2.7 + c * 0.9 + (r % 2) * 0.45, 1.05 + r * 0.3, -1.08]} s={[0.86, 0.27, 0.04]} c="#f4f6f2" shadow={false} />; })}
      <mesh position={[0, 2.55, -1.08]}><planeGeometry args={[1.7, 1.25]} /><meshBasicMaterial map={sky} /></mesh>
      <Box p={[0, 2.55, -1.05]} s={[0.06, 1.25, 0.06]} c="#a87a4f" />
      <Box p={[0, 2.55, -1.05]} s={[1.7, 0.06, 0.06]} c="#a87a4f" />
      <Box p={[0, 1.88, -0.98]} s={[2.0, 0.08, 0.3]} c="#b98a5a" />
      <Box p={[-1.25, 2.55, -1.0]} s={[0.55, 1.4, 0.05]} c="#2e7a5a" r={0.5} />
      <Box p={[1.25, 2.55, -1.0]} s={[0.55, 1.4, 0.05]} c="#2e7a5a" r={-0.5} />
      <Box p={[-2.6, 2.1, -1.0]} s={[1.2, 0.06, 0.35]} c="#8c5f3c" />
      {["#d5402c", "#eec35a", "#8f5c34"].map((c, i) => <mesh key={i} position={[-3 + i * 0.35, 2.28, -0.98]} castShadow><cylinderGeometry args={[0.12, 0.12, 0.32, 16]} /><meshStandardMaterial color={c} /></mesh>)}
      <mesh position={[0.6, 2.0, -0.95]} castShadow><sphereGeometry args={[0.16, 16, 12]} /><meshStandardMaterial color="#4f9e4c" /></mesh>
      {/* floor */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} receiveShadow><planeGeometry args={[14, 10]} /><meshStandardMaterial color="#c99a6b" /></mesh>
      {/* character behind the counter */}
      <Host f={f} pos={[0, 0, 0.05]} />
      {/* counter */}
      <Box p={[0, 0.4, 0.75]} s={[4.2, 0.8, 0.8]} c="#a5693f" />
      <Box p={[0, 0.82, 0.75]} s={[4.3, 0.06, 0.9]} c="#efeae0" />
      {[-1.5, -0.5, 0.5, 1.5].map((x, i) => <Box key={i} p={[x, 0.4, 1.16]} s={[0.85, 0.6, 0.02]} c="#93592f" shadow={false} />)}
      {props.map(([name, at, lab], i) => {
        const x = n === 1 ? 0.62 : [-0.66, -0.3, 0.66][i] ?? 0;
        const k = appear(at as number);
        const h = name === "sandwich" ? 0.5 : name === "oven" ? 0.62 : name === "oil" ? 0.42 : 0.4;
        return <group key={i}><Card name={"prop_" + name} pos={[x, 0.85, n === 1 ? 0.95 : 0.9]} h={h} k={k} />
          {label(lab as string, [x, 0.85 + h + 0.06, 0.9], k)}</group>;
      })}
    </>);
  }

  if (sc.bg === "field" || sc.bg === "desert") {
    const desert = sc.bg === "desert";
    const sky = cached("sky" + desert, () => desert ? gradTex([[0, "#6fb6ec"], [0.7, "#f4e6c8"], [1, "#f4e6c8"]]) : gradTex([[0, "#5fa9e8"], [0.75, "#d6ecf8"], [1, "#d6ecf8"]]));
    const sway = lt * 1.3;
    const cam0: [number, number, number] = sc.id === "dam" ? [-0.6, 1.6, 6.2] : [-1.0, 1.5, 5.6];
    const cam1: [number, number, number] = sc.id === "dam" ? [0.9, 1.8, 6.6] : [0.5, 1.35, 4.8];
    const look: [number, number, number] = sc.id === "dam" ? [0.5, 1.1, -0.8] : [0.2, 1.05, -0.2];
    return (<>
      <CamRig pos={add3(V(cam0, cam1, e), shake)} look={look} fov={58} />
      <mesh scale={[60, 60, 60]}><sphereGeometry args={[1, 32, 16]} /><meshBasicMaterial map={sky} side={THREE.BackSide} /></mesh>
      <fog attach="fog" args={[desert ? "#f1e2c4" : "#d6ecf8", 12, 45]} />
      <Lights sun={[5, 8, 4]} sky={desert ? "#ffe9c4" : "#cfe8ff"} ground={desert ? "#e0c08a" : "#5f8f45"} />
      <mesh position={[9, 11, -30]}><sphereGeometry args={[1.6, 24, 16]} /><meshBasicMaterial color="#fff2a8" /></mesh>
      <mesh rotation={[-Math.PI / 2, 0, 0]} receiveShadow><planeGeometry args={[80, 80]} /><meshStandardMaterial color={desert ? "#e5c48c" : "#6fae55"} /></mesh>
      {!desert && Array.from({ length: 16 }).map((_, i) => (
        <mesh key={i} position={[0, 0.012, 2 - i * 1.3]} rotation={[-Math.PI / 2, 0, 0]} receiveShadow><planeGeometry args={[30, 0.25]} /><meshStandardMaterial color={i % 2 ? "#5a9c46" : "#4f8fbf"} /></mesh>))}
      {desert && [[-6, -9, 5], [5, -12, 6], [0, -18, 8], [-10, -16, 6]].map(([x, z, r], i) => (
        <mesh key={i} position={[x, -r * 0.75, z]} receiveShadow><sphereGeometry args={[r, 32, 16]} /><meshStandardMaterial color="#dcb87e" /></mesh>))}
      <Palm p={[-3.4, 0, -7]} h={4.6} sway={sway} /><Palm p={[4.2, 0, -8]} h={5} sway={sway + 1} /><Palm p={[-6.5, 0, -12]} h={5} sway={sway + 2} /><Palm p={[7, 0, -14]} h={5.5} sway={sway + 3} />
      {desert
        ? <><House p={[-1.5, 0, -10]} s={[2.4, 1.8, 2]} c="#c9a172" /><House p={[1.4, 0, -11]} s={[1.8, 2.4, 2]} c="#bf9564" /><House p={[0, 0, -13]} s={[3, 3, 2]} c="#c79d6c" /></>
        : <><House p={[-2, 0, -12]} s={[2.2, 1.6, 1.8]} c="#eadbc0" /><House p={[1.2, 0, -14]} s={[1.6, 2.2, 1.8]} c="#e2cfa8" /></>}
      <Host f={f} pos={[-0.55, 0, 0.4]} yaw={0.25} />
      {sc.props.map(([name, at, lab], i) => {
        const k = appear(at as number, 0.45);
        if (name === "dam") return <group key={i} position={[1.3, 0, -1.8]} scale={[k, k, k]}>
          <mesh position={[-1.1, 0.25, 0]} receiveShadow><boxGeometry args={[2.2, 0.5, 3]} /><meshStandardMaterial color="#3f8fcf" roughness={0.25} /></mesh>
          <Box p={[0.2, 0.9, 0]} s={[0.7, 1.8, 3.2]} c="#b9b8b0" />
          <Box p={[0.2, 1.85, 0]} s={[0.9, 0.12, 3.3]} c="#8f8e88" />
          {[-0.9, 0, 0.9].map((z, j) => <Box key={j} p={[0.58, 0.7, z]} s={[0.06, 1.3, 0.35]} c="#9a998f" />)}
          <mesh position={[1.4, 0.06, 0]} receiveShadow><boxGeometry args={[1.8, 0.12, 3]} /><meshStandardMaterial color="#5aa7e0" roughness={0.2} /></mesh>
          {label(lab as string, [0.2, 2.2, 0], k, 0.5)}</group>;
        if (name === "olive" || name === "olive2") {
          const pos: [number, number, number] = name === "olive" ? [0.85, 0, -0.7] : [2.0, 0, -2.6];
          return <group key={i} position={pos} scale={[k, k, k]}>
            <mesh position={[0, 0.6, 0]} castShadow><cylinderGeometry args={[0.08, 0.13, 1.2, 8]} /><meshStandardMaterial color="#7b5a3a" /></mesh>
            {[[0, 1.45, 0, 0.62], [-0.45, 1.25, 0.1, 0.45], [0.45, 1.3, -0.1, 0.48], [0, 1.85, 0, 0.42]].map(([x, y, z, r], j) =>
              <mesh key={j} position={[x, y, z]} castShadow><sphereGeometry args={[r, 16, 12]} /><meshStandardMaterial color={j % 2 ? "#7f9a5c" : "#8aa866"} /></mesh>)}
            {Array.from({ length: 14 }).map((_, j) => <mesh key={j} position={[Math.sin(j * 2.3) * 0.55, 1.2 + (j % 5) * 0.15, 0.4 + Math.cos(j) * 0.15]}><sphereGeometry args={[0.04, 8, 6]} /><meshStandardMaterial color="#2c2a24" /></mesh>)}
            {label(lab as string, [0, 2.35, 0.3], k, 0.3)}</group>;
        }
        const pos: [number, number, number] = name === "sign" ? [0.85, 0, -0.3] : [0.6 + i * 0.9, 0, 0.6];
        return <group key={i}><Card name={"prop_" + name} pos={pos} h={name === "sign" ? 1.0 : 0.55} k={k} />
          {label(lab as string, [pos[0], (name === "sign" ? 1.0 : 0.55) + 0.08, pos[2]], k)}</group>;
      })}
    </>);
  }

  if (sc.bg === "space") {
    const sunK = appear(0, 0.6);
    const cam0: [number, number, number] = [0.2, 1.2, 4.2], cam1: [number, number, number] = [0.7, 1.8, 6.8];
    const stars = cached("stars", () => { const g = new THREE.BufferGeometry(); const a: number[] = [];
      for (let i = 0; i < 1500; i++) { const u = rnd() * 2 - 1, t = rnd() * Math.PI * 2, r = 80;
        a.push(r * Math.sqrt(1 - u * u) * Math.cos(t), r * u, r * Math.sqrt(1 - u * u) * Math.sin(t)); }
      g.setAttribute("position", new THREE.Float32BufferAttribute(a, 3)); return g; });
    return (<>
      <CamRig pos={add3(V(cam0, cam1, e), shake)} look={[0.6, 1.9, -1.5]} fov={60} />
      <color attach="background" args={["#0b0d26"]} />
      <points geometry={stars}><pointsMaterial color="#ffffff" size={0.35} sizeAttenuation /></points>
      <hemisphereLight args={["#9fb7ff", "#202040", 0.6]} />
      <directionalLight position={[4, 6, -6]} intensity={2.6} color="#ffe2a0" castShadow shadow-mapSize-width={2048} shadow-mapSize-height={2048}
        shadow-camera-left={-6} shadow-camera-right={6} shadow-camera-top={6} shadow-camera-bottom={-6} />
      <directionalLight position={[-2, 3, 8]} intensity={2.0} color="#dfe6ff" />
      <pointLight position={[1.5, 3, 2]} intensity={8} color="#ffd890" />
      {/* planet */}
      <mesh position={[0, -4, 0]} rotation={[0.3, lt * 0.12, 0]} receiveShadow><sphereGeometry args={[4, 64, 48]} /><meshStandardMaterial color="#3f7fcf" roughness={0.7} /></mesh>
      {[[0.3, 0.2], [1.2, 1.4], [2.3, 0.6], [4, 1.0], [5.2, 1.7]].map(([a, b], i) => (
        <mesh key={i} position={[0, -4, 0]} rotation={[b, a + lt * 0.12, 0]}><sphereGeometry args={[4.02, 32, 24, 0, 0.9, 0.5, 0.6]} /><meshStandardMaterial color="#4f9e58" /></mesh>))}
      <Host f={f} pos={[0, 0, 0]} yaw={0.1} />
      {sc.props[0]?.[0] === "moon" ? (<>
      {/* the moon, for sale */}
      <group position={[1.7, 3.5, -5]} scale={[sunK, sunK, sunK]} rotation={[0, 0, lt * 0.15]}>
        <mesh><sphereGeometry args={[1.6, 48, 32]} /><meshStandardMaterial color="#e4e2d6" roughness={0.95} emissive="#8a8878" emissiveIntensity={0.45} /></mesh>
        {[[0.5, 0.4, 0.35], [-0.6, 0.2, 0.25], [0.1, -0.6, 0.3], [-0.3, 0.8, 0.18], [0.9, -0.3, 0.2], [-1.0, -0.5, 0.22]].map(([x, y, r], i) => {
          const z = Math.sqrt(Math.max(0, 1.6 * 1.6 - x * x - y * y));
          return <mesh key={i} position={[x, y, z - 0.04]} scale={[1, 1, 0.3]}><sphereGeometry args={[r, 16, 12]} /><meshStandardMaterial color="#b9b7aa" roughness={1} /></mesh>; })}
        <mesh position={[-0.9, 1.75, 0]} rotation={[0, 0, 0.5]}><cylinderGeometry args={[0.03, 0.03, 0.9, 8]} /><meshStandardMaterial color="#777" /></mesh>
        <mesh position={[-0.88, 2.15, 0]} rotation={[0, 0, 0.5]}><boxGeometry args={[0.5, 0.3, 0.02]} /><meshStandardMaterial color="#d23a2a" /></mesh>
      </group>
      {sunK > 0 && label(sc.props[0][2] as string, [2.1, 5.7, -5], sunK, 0.5)}
      </>) : (<>
      {/* the sun, for sale */}
      <group position={[1.7, 3.6, -5]} scale={[sunK * (1 + 0.03 * Math.sin(lt * 4)), sunK * (1 + 0.03 * Math.sin(lt * 4)), sunK]} rotation={[0, 0, lt * 0.3]}>
        <mesh><sphereGeometry args={[1.5, 48, 32]} /><meshBasicMaterial color="#ffd23f" /></mesh>
        <mesh><sphereGeometry args={[1.85, 32, 24]} /><meshBasicMaterial color="#ffb02e" transparent opacity={0.35} /></mesh>
        {Array.from({ length: 14 }).map((_, i) => <mesh key={i} rotation={[0, 0, (i / 14) * Math.PI * 2]} position={[Math.cos((i / 14) * Math.PI * 2 + Math.PI / 2) * 2.1, Math.sin((i / 14) * Math.PI * 2 + Math.PI / 2) * 2.1, 0]}>
          <coneGeometry args={[0.25, 0.8, 4]} /><meshBasicMaterial color="#ffa526" /></mesh>)}
      </group>
      {sunK > 0 && label(sc.props[0][2] as string, [1.7, 6.3, -5], sunK, 0.5)}
      </>)}
    </>);
  }

  if (sc.bg === "reveal") {
    const kS = appear(0.55, 0.4);
    return (<>
      <CamRig pos={add3(V([0, 1.5, 5.9], [0, 1.35, 4.8], e), shake)} look={[0, 1.25, 0]} fov={fov} />
      <color attach="background" args={["#1c120a"]} />
      <mesh position={[0, 2, -3]} rotation={[0, 0, lt * 0.25]}><circleGeometry args={[9, 48]} /><meshBasicMaterial color="#3a2410" /></mesh>
      {Array.from({ length: 16 }).map((_, i) => <mesh key={i} position={[0, 2, -2.95]} rotation={[0, 0, (i / 16) * Math.PI * 2 + lt * 0.25]}>
        <planeGeometry args={[0.5, 18]} /><meshBasicMaterial color="#6b4316" transparent opacity={0.6} /></mesh>)}
      <ambientLight intensity={0.35} />
      <spotLight position={[0, 6, 3]} angle={0.45} penumbra={0.6} intensity={60} color="#ffe2a8" castShadow />
      <mesh rotation={[-Math.PI / 2, 0, 0]} receiveShadow><circleGeometry args={[2.2, 48]} /><meshStandardMaterial color="#5a3a1c" /></mesh>
      <Host f={f} pos={[0, 0, -0.3]} />
      <mesh position={[0, 0.17, 1.0]} castShadow receiveShadow><cylinderGeometry args={[0.45, 0.5, 0.34, 32]} /><meshStandardMaterial color="#d9b25c" metalness={0.4} roughness={0.4} /></mesh>
      <Card name={"prop_" + sc.props[0][0]} pos={[0, 0.34, 1.05]} h={0.48} k={kS} />
    </>);
  }

  // street (comments)
  return (<>
    <CamRig pos={V([0, 1.0, 5.0], [0, 1.25, 6.0], e)} look={[0, 1.7, 0]} fov={58} />
    <color attach="background" args={["#9fd0f0"]} />
    <Lights sun={[3, 8, 3]} amb={0.9} />
    <mesh rotation={[-Math.PI / 2, 0, 0]} receiveShadow><planeGeometry args={[30, 40]} /><meshStandardMaterial color="#b9a58a" /></mesh>
    {[-1, 1].map((side) => Array.from({ length: 4 }).map((_, i) => (
      <group key={`${side}${i}`} position={[side * 2.8, 0, -1 - i * 3.2]} rotation={[0, -side * 0.35, 0]}>
        <Box p={[0, 4, 0]} s={[2.6, 8, 2.8]} c={["#e7c899", "#dcb683", "#efd7ae", "#d8a978"][(i + (side > 0 ? 1 : 0)) % 4]} />
        {[1.4, 3.6, 5.8].map((y, j) => <group key={j}>
          <Box p={[-side * 1.31, y + 0.6, 0]} s={[0.04, 1.1, 1.0]} c="#4d7388" shadow={false} />
          <Box p={[-side * 1.5, y, 0]} s={[0.45, 0.08, 1.3]} c="#cfa67a" />
          <Box p={[-side * 1.7, y + 0.35, 0]} s={[0.04, 0.6, 1.3]} c="#333" />
        </group>)}
      </group>)))}
    <Host f={f} pos={[0, 0, 0.6]} />
  </>);
};

// ---------- HTML overlays ----------
const FontLoader: React.FC = () => {
  const [h] = useState(() => delayRender("font"));
  useEffect(() => {
    const ff = new FontFace("Cairo", `url(${staticFile("Cairo.ttf")})`, { weight: "200 1000" });
    ff.load().then((f) => { (document as any).fonts.add(f); continueRender(h); });
  }, [h]);
  return null;
};

const Rich: React.FC<{ text: string; hi?: string }> = ({ text, hi = "#ffce2e" }) => {
  const parts = text.split("*");
  return <>{parts.map((p, i) => <span key={i} style={{ color: i % 2 ? hi : "#fff" }}>{p}</span>)}</>;
};
const outline = (w: number) => ({ WebkitTextStroke: `${w}px #1a120a`, paintOrder: "stroke fill" as any, textShadow: "0 8px 0 rgba(0,0,0,0.35)" });

const Overlay: React.FC<{ f: number }> = ({ f }) => {
  const si = sceneAt(f); const sc = TL.scenes[si] as Scene; const fi = f - sc.start; const lt = fi / FPS;
  const st = TL.frames[f];
  const b = sc.bounds as number[];
  let ci = 0; while (ci < sc.caps.length - 1 && lt >= b[ci + 1]) ci++;
  const ck = easeBack((lt - b[ci]) / 0.18);
  const hud = !["hook", "focus", "comments"].includes(sc.id);
  const capY = { kitchen: 1430, reveal: 1500, street: 1560, space: 1580 }[sc.bg as string] ?? 1500;
  const big = sc.big as any;
  const bigK = big ? easeBack((lt - big[1] * sc.vdur) / 0.45) : 0;
  const addT = sc.add ? lt - (sc.add_at ?? 0) * sc.vdur : -1;
  return (
    <AbsoluteFill style={{ fontFamily: "Cairo", fontWeight: 900, direction: "rtl" }}>
      <AbsoluteFill style={{ background: "radial-gradient(ellipse at 50% 45%, rgba(0,0,0,0) 55%, rgba(20,10,0,0.38) 100%)" }} />
      {hud && <div style={{ position: "absolute", top: 110, width: "100%", display: "flex", flexDirection: "column", alignItems: "center", gap: 14 }}>
        <div style={{ background: st.h ? "#ffce2e" : "rgba(28,20,12,0.9)", color: st.h ? "#24160a" : "#ffd84a", border: "5px solid #ffce2e",
          borderRadius: 60, padding: "6px 42px", fontSize: 50, transform: `scale(${st.h ? 1.08 : 1})`, boxShadow: "0 10px 30px rgba(0,0,0,0.35)" }}>
          الحساب: {st.v} جنيه</div>
        {sc.step && <div style={{ background: "rgba(255,255,255,0.95)", color: "#24160a", borderRadius: 40, padding: "2px 30px", fontSize: 34, fontWeight: 700 }}>{sc.step}</div>}
      </div>}
      {sc.add && addT > 0 && addT < 1.0 && (() => { const u = addT / 1.0;
        return <div style={{ position: "absolute", top: 330 - u * 70, width: "100%", textAlign: "center", fontSize: 86, color: "#7dff7a",
          opacity: 1 - Math.max(0, u - 0.6) / 0.4, transform: `scale(${easeBack(u / 0.25)})`, direction: "ltr", ...outline(14) }}>
          +{(sc.add as number).toLocaleString("ar-EG")}</div>; })()}
      {big && bigK > 0 && <div style={{ position: "absolute", top: sc.bg === "reveal" ? 235 : 230, width: "100%", textAlign: "center", transform: `scale(${bigK})` }}>
        <div style={{ fontSize: 160, lineHeight: 1.1, color: "#ffce2e", ...outline(20) }}>{big[0]}</div>
        <div style={{ fontSize: 86, color: "#fff", ...outline(14) }}>جنيه</div></div>}
      {sc.bg === "street" && TL.comments.map((c: string, i: number) => { const k = easeBack((lt - 0.3 - i * 0.42) / 0.3); if (k <= 0) return null;
        return <div key={i} style={{ position: "absolute", top: 260 + i * 150, [i % 2 ? "left" : "right"]: 90, transform: `scale(${k})`,
          background: "#fff", borderRadius: 50, padding: "10px 34px 10px 24px", fontSize: 42, fontWeight: 700, color: "#333",
          display: "flex", alignItems: "center", gap: 18, boxShadow: "0 10px 24px rgba(0,0,0,0.25)" }}>
          <span style={{ width: 56, height: 56, borderRadius: 28, background: ["#f6b26b", "#93c47d", "#6fa8dc", "#c27ba0", "#e06666", "#ffd966"][i % 6], display: "inline-block" }} />{c}</div>; })}
      <div style={{ position: "absolute", top: capY, width: "100%", textAlign: "center", padding: "0 60px", boxSizing: "border-box",
        fontSize: 96, lineHeight: 1.25, transform: `scale(${0.85 + 0.15 * ck})`, ...outline(16) }}>
        <Rich text={sc.caps[ci]} /></div>
    </AbsoluteFill>);
};

export const Video: React.FC = () => {
  const f = useCurrentFrame();
  const ready = useAllTextures();
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <FontLoader />
      {ready && <ThreeCanvas width={W} height={H} shadows gl={{ antialias: true, preserveDrawingBuffer: true }} camera={{ fov: 38, near: 0.05, far: 300 }}>
        <World f={f} />
      </ThreeCanvas>}
      <Overlay f={f} />
      <Audio src={staticFile("mix.wav")} />
    </AbsoluteFill>);
};
