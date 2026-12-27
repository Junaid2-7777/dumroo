"use client";

import { useEffect, useRef } from "react";
import * as THREE from "three";

// A closed, two-sided cell. The two poles are the centers of the depressions.
// Joining the rings across the equator keeps the rolled edge continuous.
function membrane(segments, rings) {
  const positions = [],
    indices = [];
  const vertex = (latitude, longitude) => {
    const r = Math.sin(latitude);
    const x = r * Math.cos(longitude),
      y = r * Math.sin(longitude);
    const r2 = r * r;
    const profile = 0.416 * Math.cos(latitude) * (0.207 + 2.003 * r2 - 1.123 * r2 * r2);
    const stretch =
      1 +
      0.025 * Math.sin(4 * x - 2 * y) +
      0.012 * Math.sin(8 * y + 2 * x) +
      0.003 * Math.sin(13 * x + 10 * y) * Math.cos(6 * y);
    const flex =
      0.05 * Math.sin(3 * x + 2 * y) +
      0.025 * Math.cos(5 * y - x) +
      0.008 * Math.sin(9 * x + 4 * y) * Math.sin(8 * y - x);
    positions.push(x * stretch, 0.979 * y * stretch, profile * stretch + flex);
  };
  vertex(0, 0);
  for (let j = 1; j < rings; j++) {
    for (let i = 0; i < segments; i++) vertex((Math.PI * j) / rings, (2 * Math.PI * i) / segments);
  }
  const bottom = positions.length / 3;
  vertex(Math.PI, 0);
  for (let i = 0; i < segments; i++) {
    const next = (i + 1) % segments;
    indices.push(0, 1 + i, 1 + next, bottom, bottom - segments + next, bottom - segments + i);
    for (let j = 0; j < rings - 2; j++) {
      const a = 1 + j * segments + i,
        b = 1 + j * segments + next;
      indices.push(a, a + segments, b, b, a + segments, b + segments);
    }
  }
  const shape = new THREE.BufferGeometry();
  shape.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  shape.setIndex(indices);
  shape.computeVertexNormals();
  return shape;
}

// Authored in display color, from the dark red center to the cool backlight.
// The noise follows the surface as the mesh turns.
const cellVertex = /* glsl */ `
  varying vec3 p, n, eye;
  void main() {
    vec4 view = modelViewMatrix * vec4(position, 1.);
    p = position;
    n = normalize(normalMatrix * normal);
    eye = -view.xyz;
    gl_Position = projectionMatrix * view;
  }
`;

const cellFragment = /* glsl */ `
  uniform sampler2D textureField;
  uniform float exposure;
  varying vec3 p, n, eye;
  float sat(float x) { return clamp(x,0.,1.); }
  float sheen(vec3 N, vec3 V, vec3 L, float power) {
    return pow(sat(dot(N, normalize(V + L))), power);
  }
  void main() {
    vec3 V = normalize(eye);
    vec2 st = p.xy + p.z * vec2(.32, -.47);
    vec3 micro = texture2D(textureField, st * 1.04).rgb - .5 + .76*(texture2D(textureField,p.zy*1.04-p.x*.65).rgb-.5);
    vec3 grain = texture2D(textureField, st * .33 + p.zy * .26).rgb - .5 + .5*(texture2D(textureField,p.xz*.25+p.y*.19).rgb-.5);
    float mottling = texture2D(textureField, .073 * st).r - .5 + .6*(texture2D(textureField, .025 * p.zy+.01*p.x).r-.5);
    vec3 N = normalize(n + .13 * micro + .069 * grain);
    float facing = sat(dot(normalize(n), V));
    float fresnel = pow(1. - facing, 2.05);
    float depth = smoothstep(.02,.77,length(p.xy));
    vec3 key = normalize(vec3(-.55,.85,-.32));
    vec3 edge = normalize(vec3(.64,.80,-.27));
    vec3 fill = normalize(vec3(.28,-.83,.62));
    float diffuse = pow(sat((dot(N,key) + .42) / 1.42),1.43);
    float back = pow(sat((dot(N,edge) + .36) / 1.36),1.9);
    float bounce = pow(sat((dot(N,fill) + .5) / 1.5),1.8);
    float transmission = sat(.64 + .32 * depth - .17 * facing);
    vec3 red = vec3(.112,.006,.034) + vec3(.65,.042,.044) * diffuse
      + vec3(.52,.034,.014) * back + vec3(.215,.016,.03) * bounce;
    red *= (.35 + .65 * depth) * (1. + micro.r*.19 + grain.g*.165 + mottling*.13);
    red += vec3(.33,.046,.038) * fresnel * transmission;
    red += vec3(.79,.29,.23) * (.37 * sheen(N,V,key,12.) + .62 * sheen(N,V,key,70.)) * depth;
    vec3 glint = vec3(.48,.76,1.);
    red += glint * (.42 * pow(1. - facing, 3.) * sat(.24 + dot(N,normalize(vec3(.26,.98,-.56)))) + .20 * sheen(N,V,normalize(vec3(.31,.93,-.82)),24.));
    red += glint * (.46 * sheen(N,V,edge,15.) + .73 * sheen(N,V,edge,88.)
      + sqrt(fresnel) * sat(dot(N,edge)) * .68);
    red += vec3(.72,.24,.35) * (sheen(N,V,fill,9.) * .15 + sheen(N,V,fill,32.)*.11) * (.32+.68*depth);
    vec3 haze = mix(vec3(.018,.041,.089),vec3(.066,.20,.33),sat(.23 + .43*n.y));
    gl_FragColor = vec4(mix(haze, red, exposure),1.);
  }
`;

const planeVertex = /* glsl */ `
  varying vec2 coord;
  void main() {
    coord = uv;
    gl_Position = vec4(position.xy,0.,1.);
  }
`;

// Defocus the two independent depth layers with a soft aperture. Blur
// premultiplied color and coverage together to avoid black fringes.
const aperture = /* glsl */ `
  varying vec2 coord;
  uniform sampler2D layer;
  uniform vec2 radius;
  vec4 unfocused() {
    vec4 sum = textureLod(layer,coord,1.25);
    for(int i=0;i<8;i++) {
      float a = float(i) * .78539816;
      sum += textureLod(layer,coord + radius * vec2(cos(a),sin(a)),1.25);
    }
    return sum / 9.;
  }
`;

const plasma =
  aperture +
  /* glsl */ `
  uniform float aspect, mobile, time;
  uniform vec2 focus;
  uniform sampler2D textureField;
  void main() {
    vec2 s = coord;
    vec2 light = (s - vec2(.84,1.17)) * vec2(aspect,1.);
    vec2 halo = (s - focus) * vec2(aspect,1.);
    float glow = exp(-1.85 * dot(light,light));
    float ray = light.x / light.y;
    float volume = textureLod(textureField,vec2(.12 * ray + time*.00065,.25),2.8).r;
    vec3 base = vec3(.016,.039,.086);
    vec3 field = base + vec3(.015,.074,.116) * exp(-1.35 * dot(halo,halo));
    field += vec3(.032,.16,.29) * glow * (.75 + .57*volume);
    field += vec3(.23,.34,.46) * (1. - .65*mobile) * exp(-8. * dot(light,light));
    vec4 layerColor = unfocused();
    vec3 result = field * (1. - layerColor.a) + layerColor.rgb;
    float fade = mix(smoothstep(.18,.66,s.x),smoothstep(.34,.622,s.y),mobile);
    result = mix(base, result, fade);
    result += (texture2D(textureField,gl_FragCoord.xy/256.).r-.5) * .016;
    gl_FragColor = vec4(result,1.);
  }
`;

const moteVertex = /* glsl */ `
  uniform float time, sizeUnit, mobile;
  uniform vec2 drift;
  attribute vec3 style;
  varying vec3 tint;
  varying float opacity;
  void main() {
    vec2 p = position.xy;
    float d = position.z;
    p.x += .014 * sin(time*.24 + style.x*3.) + drift.x*d;
    p.y += .019 * cos(time*.17 + style.x*6.) + drift.y*d;
    float mask = mix(smoothstep(.31,.69,p.x),smoothstep(.25,.62,p.y),mobile);
    tint = mix(vec3(.53,.82,1.),vec3(1.,.64,.48),step(.84,style.z));
    opacity = style.y * mask * (.83 + .17 * sin(time + style.x));
    gl_Position = vec4(p * 2. - 1.,d,1.);
    gl_PointSize = max(1.,style.x * sizeUnit);
  }
`;
const moteFragment = /* glsl */ `
  varying vec3 tint;
  varying float opacity;
  void main() {
    vec2 v = gl_PointCoord * 2. - 1.;
    float spot = pow(max(0.,1. - dot(v,v)),2.);
    gl_FragColor = vec4(tint,spot * opacity);
  }
`;

export default function BloodScene() {
  const canvas = useRef(null);

  useEffect(() => {
    const element = canvas.current;
    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ canvas: element, alpha: true, antialias: true });
    } catch {
      return; // Leave the static fallback visible without WebGL.
    }
    const camera = new THREE.PerspectiveCamera(34, 1, 0.1, 50);
    const far = new THREE.Scene(),
      near = new THREE.Scene(),
      main = new THREE.Scene();
    const resources = [];
    const track = (resource) => {
      resources.push(resource);
      return resource;
    };
    let seed = 724310;
    const random = () => {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      return seed / 4294967296;
    };
    const noise = track(
      new THREE.DataTexture(
        Uint8Array.from({ length: 256 * 256 * 4 }, () => random() * 256),
        256,
        256,
      ),
    );
    noise.wrapS = noise.wrapT = THREE.RepeatWrapping;
    noise.magFilter = THREE.LinearFilter;
    noise.minFilter = THREE.LinearMipmapLinearFilter;
    noise.generateMipmaps = true;
    noise.needsUpdate = true;
    const soft = () =>
      track(
        new THREE.WebGLRenderTarget(1, 1, {
          minFilter: THREE.LinearMipmapLinearFilter,
          generateMipmaps: true,
        }),
      );
    const distant = soft(),
      close = soft();
    const quad = track(new THREE.PlaneGeometry(2, 2));
    const env = {
      time: { value: 0 },
      textureField: { value: noise },
      aspect: { value: 1 },
      mobile: { value: 0 },
      focus: { value: new THREE.Vector2() },
    };
    function layer(target, front, order) {
      const radius = new THREE.Vector2();
      const material = track(
        new THREE.ShaderMaterial({
          uniforms: { ...env, layer: { value: target.texture }, radius: { value: radius } },
          vertexShader: planeVertex,
          fragmentShader: front ? aperture + "void main(){ gl_FragColor = unfocused(); }" : plasma,
          depthTest: false,
          depthWrite: false,
          transparent: front,
          premultipliedAlpha: true,
        }),
      );
      const plane = new THREE.Mesh(quad, material);
      plane.renderOrder = order;
      plane.frustumCulled = false;
      main.add(plane);
      return radius;
    }
    const farRadius = layer(distant, false, -10),
      nearRadius = layer(close, true, 10);
    const detailed = track(membrane(160, 104)),
      simple = track(membrane(56, 36));
    const cells = [];
    function cell(scene, x, y, size, distance, tilt, roll, exposure) {
      const material = track(
        new THREE.ShaderMaterial({
          uniforms: { textureField: env.textureField, exposure: { value: exposure } },
          vertexShader: cellVertex,
          fragmentShader: cellFragment,
        }),
      );
      const mesh = new THREE.Mesh(scene === main ? detailed : simple, material);
      scene.add(mesh);
      cells.push({ mesh, x, y, size, distance, tilt, roll, phase: random() * Math.PI * 2 });
    }
    cell(main, 0.724, 0.47, 0.447, 6.4, -0.96, 0.55, 1);
    cell(far, 0.465, 0.212, 0.135, 9, 1.18, -0.33, 0.67);
    cell(far, 1.008, 0.089, 0.157, 8, -0.89, -0.8, 0.7);
    cell(far, 0.775, 0.04, 0.064, 15, 1.2, 0.69, 0.26);
    cell(far, 0.59, 0.148, 0.046, 18, 0.67, -0.87, 0.3);
    cell(far, 0.335, 0.457, 0.062, 12, 0.77, 0.73, 0.42);
    cell(far, 0.963, 0.86, 0.148, 8.9, 1.12, 0.48, 0.68);
    cell(far, 0.495, 0.817, 0.099, 9, -0.66, -0.46, 0.69);
    cell(far, 0.83, 0.88, 0.054, 15, 0.92, 0.18, 0.4);
    cell(far, 0.401, 0.89, 0.061, 13, 1.25, 0.71, 0.42);
    cell(far, 1.08, 0.414, 0.076, 13, 1.2, -0.78, 0.41);
    cell(near, 0.612, 1.19, 0.403, 3.6, 1.19, -0.13, 0.62);
    cell(near, 1.158, 0.51, 0.352, 3.3, 0.39, 0.25, 0.49);

    const points = [],
      styles = [],
      drift = new THREE.Vector2();
    const sizeUnit = { value: 1 };
    for (let i = 0; i < 1650; i++) {
      const blur = random();
      points.push(random() * 1.13 - 0.06, random() * 1.12 - 0.06, random() * 1.88 - 0.94);
      const diameter = blur < 0.02 ? 14 + random() * 24 : 0.85 + Math.pow(random(), 5) * 6;
      styles.push(diameter, blur < 0.02 ? 0.125 : 0.16 + random() * 0.58, random());
    }
    const motes = track(new THREE.BufferGeometry());
    motes.setAttribute("position", new THREE.Float32BufferAttribute(points, 3));
    motes.setAttribute("style", new THREE.Float32BufferAttribute(styles, 3));
    const sparks = new THREE.Points(
      motes,
      track(
        new THREE.ShaderMaterial({
          uniforms: { time: env.time, mobile: env.mobile, drift: { value: drift }, sizeUnit },
          vertexShader: moteVertex,
          fragmentShader: moteFragment,
          blending: THREE.AdditiveBlending,
          transparent: true,
          depthWrite: false,
        }),
      ),
    );
    sparks.frustumCulled = false;
    main.add(sparks);

    const reduced = matchMedia("(prefers-reduced-motion: reduce)");
    const cursor = new THREE.Vector2(),
      aim = new THREE.Vector2();
    let width = 0,
      height = 0,
      active = true,
      paused = false,
      lost = false;
    let frame = 0,
      last = 0,
      elapsed = 0,
      announced = false;
    const moving = () => !paused && active && !lost && !reduced.matches && !document.hidden;
    function resize() {
      width = element.clientWidth;
      height = element.clientHeight;
      if (!width || !height) return;
      const ratio = Math.min(1.8, devicePixelRatio, Math.sqrt(1950000 / (width * height)));
      renderer.setPixelRatio(ratio);
      renderer.setSize(width, height, false);
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
      env.aspect.value = camera.aspect;
      env.mobile.value = THREE.MathUtils.smoothstep(1.16 - camera.aspect, 0, 0.36);
      sizeUnit.value = ratio * Math.max(0.75, Math.min(1.15, width / 1440));
      distant.setSize(Math.max(1, Math.round(width * 0.44)), Math.max(1, Math.round(height * 0.44)));
      close.setSize(Math.max(1, Math.round(width * 0.14)), Math.max(1, Math.round(height * 0.14)));
      farRadius.set(0.0055 / camera.aspect, 0.0055);
      nearRadius.set(0.016 / camera.aspect, 0.016);
      draw();
    }
    function draw() {
      if (!width || !height || lost) return;
      const t = elapsed,
        mobile = env.mobile.value;
      env.time.value = t;
      drift.set(cursor.x * 0.017, cursor.y * -0.014);
      for (const [index, c] of cells.entries()) {
        const { mesh, distance: z, phase } = c;
        const h = 2 * z * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
        const w = h * camera.aspect;
        const movement = index === 0 ? 0.011 : 0.019;
        const x =
          0.705 -
          mobile * 0.126 +
          (c.x - 0.724) * (1 + mobile * 0.81) +
          movement * Math.sin(t * 0.26 + phase) +
          (cursor.x * 0.068) / z;
        const y =
          0.47 -
          mobile * 0.165 +
          (c.y - 0.47) * (1 - mobile * 0.28) +
          (mesh.parent === near ? 0.39 * mobile : 0) +
          movement * Math.cos(t * 0.35 + phase) +
          (cursor.y * 0.053) / z;
        mesh.position.set((x - 0.5) * w, (0.5 - y) * h, -z);
        mesh.scale.setScalar(Math.min(w * (1 + mobile * 0.68), h * 2.1) * c.size * 0.5);
        mesh.lookAt(camera.position);
        mesh.rotateZ(c.roll + 0.051 * Math.sin(0.18 * t + phase));
        mesh.rotateX(c.tilt + 0.068 * Math.sin(0.29 * t + phase) + cursor.y * 0.062);
        mesh.rotateY(cursor.x * 0.07);
        mesh.rotateZ(phase + t * 0.063);
        if (index === 0) env.focus.value.set(x, 1 - y);
      }
      renderer.setRenderTarget(distant);
      renderer.render(far, camera);
      renderer.setRenderTarget(close);
      renderer.render(near, camera);
      renderer.setRenderTarget(null);
      renderer.render(main, camera);
      if (!announced) {
        announced = true;
        window.dispatchEvent(new Event("sq-scene"));
      }
    }
    function tick(now) {
      if (!moving()) return;
      frame = requestAnimationFrame(tick);
      if (now - last < 1000 / 48) return;
      const delta = Math.min(0.07, (now - last) / 1000);
      last = now;
      elapsed += delta;
      cursor.lerp(aim, 1 - Math.exp(-3.4 * delta));
      draw();
    }
    function schedule() {
      cancelAnimationFrame(frame);
      last = performance.now();
      if (moving()) frame = requestAnimationFrame(tick);
    }
    function point(event) {
      if (event.pointerType === "mouse" && moving()) {
        aim.set((2 * event.clientX) / innerWidth - 1, (2 * event.clientY) / innerHeight - 1);
      }
    }
    function pause(event) {
      paused = event.detail === true;
      schedule();
    }
    function suspend(event) {
      event.preventDefault();
      lost = true;
      schedule();
    }
    function restore() {
      lost = false;
      announced = false;
      resize();
      schedule();
    }
    const visibility = new IntersectionObserver(([entry]) => {
      active = entry.isIntersecting;
      schedule();
    });
    const observer = new ResizeObserver(resize);
    visibility.observe(element);
    observer.observe(element);
    window.addEventListener("pointermove", point, { passive: true });
    window.addEventListener("sq-pause", pause);
    document.addEventListener("visibilitychange", schedule);
    reduced.addEventListener("change", schedule);
    element.addEventListener("webglcontextlost", suspend);
    element.addEventListener("webglcontextrestored", restore);
    resize();
    schedule();
    return () => {
      cancelAnimationFrame(frame);
      visibility.disconnect();
      observer.disconnect();
      window.removeEventListener("pointermove", point);
      window.removeEventListener("sq-pause", pause);
      document.removeEventListener("visibilitychange", schedule);
      reduced.removeEventListener("change", schedule);
      element.removeEventListener("webglcontextlost", suspend);
      element.removeEventListener("webglcontextrestored", restore);
      for (const resource of resources) resource.dispose();
      renderer.dispose();
    };
  }, []);

  return (
    <canvas
      ref={canvas}
      aria-hidden="true"
      style={{
        position: "absolute",
        inset: 0,
        width: "100%",
        height: "100%",
        pointerEvents: "none",
      }}
    />
  );
}
