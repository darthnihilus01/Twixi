import { useEffect, useRef, useState } from "react";
import * as THREE from "three";

export type MascotMode = "idle" | "listening" | "thinking" | "done";

const MODE_COPY: Record<
  MascotMode,
  { label: string; frame: string; caption: string; bounceSpeed: number; tiltZ: number }
> = {
  idle: {
    label: "Idle",
    frame: "/clay-assets/frames/idle_0.png",
    caption: "Waiting quietly in your GNOME corner for \"hey twixi\".",
    bounceSpeed: 1.5,
    tiltZ: 0,
  },
  listening: {
    label: "Listening",
    frame: "/clay-assets/frames/listening_0.png",
    caption: "Capturing voice over PipeWire with local silence gating.",
    bounceSpeed: 3.1,
    tiltZ: 0.08,
  },
  thinking: {
    label: "Thinking",
    frame: "/clay-assets/frames/thinking_0.png",
    caption: "Checking MemoryOS context and routing the safest tool.",
    bounceSpeed: 2.2,
    tiltZ: -0.07,
  },
  done: {
    label: "Celebrating",
    frame: "/clay-assets/frames/done_0.png",
    caption: "Sent the YouTube link to Aditya in the background.",
    bounceSpeed: 4.0,
    tiltZ: 0.03,
  },
};

function createRoundedTriangleShape(): THREE.Shape {
  const shape = new THREE.Shape();
  // Smooth rounded clay triangle silhouette matching clay_body.png
  shape.moveTo(0, 1.25);
  shape.bezierCurveTo(0.32, 1.24, 0.55, 0.85, 0.88, 0.12);
  shape.bezierCurveTo(1.16, -0.5, 1.22, -0.82, 0.96, -0.96);
  shape.bezierCurveTo(0.68, -1.08, -0.68, -1.08, -0.96, -0.96);
  shape.bezierCurveTo(-1.22, -0.82, -1.16, -0.5, -0.88, 0.12);
  shape.bezierCurveTo(-0.55, 0.85, -0.32, 1.24, 0, 1.25);
  return shape;
}

export default function ClayStage3D() {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const modeRef = useRef<MascotMode>("idle");

  const [mode, setMode] = useState<MascotMode>("idle");
  const [reducedMotion, setReducedMotion] = useState(false);
  const [webglFailed, setWebglFailed] = useState(false);

  useEffect(() => {
    modeRef.current = mode;
  }, [mode]);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    setReducedMotion(mq.matches);
    const onChange = () => setReducedMotion(mq.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  useEffect(() => {
    if (reducedMotion || webglFailed) return;
    const canvas = canvasRef.current;
    const shell = containerRef.current;
    if (!canvas || !shell) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
    } catch {
      setWebglFailed(true);
      return;
    }

    renderer.setClearColor(0x000000, 0);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.04;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(34, 4 / 3, 0.1, 50);
    camera.position.set(0, 0.18, 4.9);

    const group = new THREE.Group();
    scene.add(group);

    // Sculpted clay triangle body
    const bodyGeo = new THREE.ExtrudeGeometry(createRoundedTriangleShape(), {
      depth: 0.42,
      bevelEnabled: true,
      bevelThickness: 0.22,
      bevelSize: 0.18,
      bevelSegments: 10,
      curveSegments: 24,
    });
    bodyGeo.center();

    const clayMat = new THREE.MeshStandardMaterial({
      color: 0xf2b705,
      roughness: 0.54,
      metalness: 0.04,
      emissive: 0x3b2600,
      emissiveIntensity: 0.08,
    });
    const bodyMesh = new THREE.Mesh(bodyGeo, clayMat);
    bodyMesh.castShadow = true;
    bodyMesh.receiveShadow = true;
    group.add(bodyMesh);

    // Glossy obsidian eyes
    const eyeGeo = new THREE.SphereGeometry(0.115, 20, 20);
    const eyeMat = new THREE.MeshPhysicalMaterial({
      color: 0x16181d,
      roughness: 0.12,
      metalness: 0.05,
      clearcoat: 1.0,
      clearcoatRoughness: 0.08,
    });
    const leftEye = new THREE.Mesh(eyeGeo, eyeMat);
    leftEye.position.set(-0.27, -0.05, 0.41);
    const rightEye = new THREE.Mesh(eyeGeo, eyeMat);
    rightEye.position.set(0.27, -0.05, 0.41);
    group.add(leftEye, rightEye);

    // Subtle rosy cheeks
    const cheekGeo = new THREE.SphereGeometry(0.1, 16, 16);
    cheekGeo.scale(1.2, 0.72, 0.35);
    const cheekMat = new THREE.MeshStandardMaterial({
      color: 0xf28b72,
      roughness: 0.72,
      metalness: 0.0,
    });
    const leftCheek = new THREE.Mesh(cheekGeo, cheekMat);
    leftCheek.position.set(-0.46, -0.25, 0.38);
    const rightCheek = new THREE.Mesh(cheekGeo, cheekMat);
    rightCheek.position.set(0.46, -0.25, 0.38);
    group.add(leftCheek, rightCheek);

    // Smile arc
    const smileCurve = new THREE.QuadraticBezierCurve3(
      new THREE.Vector3(-0.14, -0.25, 0.42),
      new THREE.Vector3(0, -0.35, 0.44),
      new THREE.Vector3(0.14, -0.25, 0.42)
    );
    const smileGeo = new THREE.TubeGeometry(smileCurve, 16, 0.028, 8, false);
    const smileMat = new THREE.MeshStandardMaterial({ color: 0x2b1d0e, roughness: 0.5 });
    const smileMesh = new THREE.Mesh(smileGeo, smileMat);
    group.add(smileMesh);

    // Studio lighting
    const ambient = new THREE.AmbientLight(0xfff8e7, 0.82);
    scene.add(ambient);

    const keyLight = new THREE.DirectionalLight(0xffffff, 1.9);
    keyLight.position.set(2.8, 3.8, 4.4);
    keyLight.castShadow = true;
    keyLight.shadow.mapSize.set(512, 512);
    scene.add(keyLight);

    const rimLight = new THREE.DirectionalLight(0xffe082, 0.9);
    rimLight.position.set(-3.5, 1.6, -2.5);
    scene.add(rimLight);

    const shadowPlane = new THREE.Mesh(
      new THREE.PlaneGeometry(5.5, 5.5),
      new THREE.ShadowMaterial({ opacity: 0.14 })
    );
    shadowPlane.position.set(0, -1.42, 0);
    shadowPlane.rotation.x = -Math.PI / 2;
    shadowPlane.receiveShadow = true;
    scene.add(shadowPlane);

    const resize = () => {
      const w = Math.max(1, shell.clientWidth);
      const h = Math.max(1, shell.clientHeight);
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75));
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    };
    resize();

    let pointerX = 0;
    let pointerY = 0;
    const onPointerMove = (e: PointerEvent) => {
      const rect = shell.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      pointerX = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      pointerY = ((e.clientY - rect.top) / rect.height) * 2 - 1;
    };
    const onPointerLeave = () => {
      pointerX = 0;
      pointerY = 0;
    };
    shell.addEventListener("pointermove", onPointerMove);
    shell.addEventListener("pointerleave", onPointerLeave);
    window.addEventListener("resize", resize);

    let inView = true;
    const observer = new IntersectionObserver(
      (entries) => {
        inView = entries[0]?.isIntersecting ?? true;
      },
      { threshold: 0.05 }
    );
    observer.observe(shell);

    let rafId = 0;
    let elapsed = 0;
    let prevTime = performance.now();
    let blinkCountdown = 2.6;
    let blinkTimer = 0;

    const tick = (now: number) => {
      rafId = requestAnimationFrame(tick);
      const dt = Math.min(0.05, Math.max(0.001, (now - prevTime) / 1000));
      prevTime = now;
      if (!inView || document.hidden) return;

      elapsed += dt;
      const spec = MODE_COPY[modeRef.current];

      // Gentle breathing and pointer tracking
      const targetRotY = pointerX * 0.28 + Math.sin(elapsed * 0.8) * 0.06;
      const targetRotX = pointerY * 0.16;
      const targetPosY = Math.sin(elapsed * spec.bounceSpeed) * (modeRef.current === "done" ? 0.12 : 0.05);

      group.rotation.y += (targetRotY - group.rotation.y) * Math.min(1, dt * 6);
      group.rotation.x += (targetRotX - group.rotation.x) * Math.min(1, dt * 6);
      group.rotation.z += (spec.tiltZ - group.rotation.z) * Math.min(1, dt * 6);
      group.position.y += (targetPosY - group.position.y) * Math.min(1, dt * 7);

      // Natural blinking
      blinkCountdown -= dt;
      if (blinkCountdown <= 0) {
        blinkTimer = 0.14;
        blinkCountdown = 2.8 + Math.random() * 2.4;
      }
      let eyeScaleY = 1;
      if (blinkTimer > 0) {
        blinkTimer = Math.max(0, blinkTimer - dt);
        const phase = blinkTimer / 0.14;
        eyeScaleY = 0.12 + 0.88 * Math.abs(2 * phase - 1);
      }
      leftEye.scale.y = eyeScaleY;
      rightEye.scale.y = eyeScaleY;

      renderer.render(scene, camera);
    };
    rafId = requestAnimationFrame(tick);

    return () => {
      cancelAnimationFrame(rafId);
      observer.disconnect();
      window.removeEventListener("resize", resize);
      shell.removeEventListener("pointermove", onPointerMove);
      shell.removeEventListener("pointerleave", onPointerLeave);
      bodyGeo.dispose();
      clayMat.dispose();
      eyeGeo.dispose();
      eyeMat.dispose();
      cheekGeo.dispose();
      cheekMat.dispose();
      smileGeo.dispose();
      smileMat.dispose();
      shadowPlane.geometry.dispose();
      (shadowPlane.material as THREE.Material).dispose();
      renderer.dispose();
    };
  }, [reducedMotion, webglFailed]);

  const active = MODE_COPY[mode];

  return (
    <div className="clay-stage-card">
      <div
        ref={containerRef}
        className="clay-stage-viewport"
        aria-label="Interactive Twixi 3D clay mascot preview"
      >
        {reducedMotion || webglFailed ? (
          <img
            src={active.frame}
            alt={`Twixi mascot in ${active.label} state`}
            className="clay-stage-fallback"
            width={200}
            height={200}
          />
        ) : (
          <canvas ref={canvasRef} className="clay-stage-canvas" />
        )}
      </div>

      <div className="clay-speech-bar" role="status" aria-live="polite">
        <span>{active.caption}</span>
        <img
          src={active.frame}
          alt={`Twixi ${active.label} badge`}
          width={36}
          height={36}
          style={{ flexShrink: 0 }}
        />
      </div>

      <div className="state-tabs" role="group" aria-label="Preview Twixi companion states">
        {(Object.keys(MODE_COPY) as MascotMode[]).map((key) => (
          <button
            key={key}
            type="button"
            className="state-tab"
            aria-pressed={mode === key}
            onClick={() => setMode(key)}
          >
            {MODE_COPY[key].label}
          </button>
        ))}
      </div>
    </div>
  );
}
