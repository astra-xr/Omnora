// Refract a procedural light field through an animated, rippled glass surface.
// The square GL viewport covers just the sphere and its immediate halo.
function createGlass(canvas) {
  const gl = canvas.getContext('webgl', {antialias: false, depth: false, premultipliedAlpha: false});
  if (!gl) return null;

  const vertex = `
    attribute vec2 position;
    varying vec2 uv;
    void main() {
      uv = position * 1.34;
      gl_Position = vec4(position, 0., 1.);
    }`;
  const fragment = `
    precision highp float;
    varying vec2 uv;
    uniform float time;
    uniform vec2 touch;
    uniform vec3 wave;

    mat2 turn(float a) {
      return mat2(cos(a), sin(a), -sin(a), cos(a));
    }

    // Smooth domain warping keeps folds continuous across the visible rim.
    vec2 currents(vec2 p, float t) {
      p += .22 * sin(p.yx*3.7 + vec2(t, -t*.83));
      p += .12 * cos(turn(.85)*p*6.2 - t*.69);
      p += .047 * sin(turn(-.58)*p*11. + t*.72);
      return p;
    }

    float surface(vec2 p, float t) {
      float d = length(p-wave.xy) - wave.z*1.32;
      float ripple = .065*cos(21.*d)*exp(-6.*abs(d)-wave.z*1.25);
      vec2 q = mix(p,currents(p,t),.87);
      return length(p) - .21*dot(p, q-p) + .039*sin(5.*q.x+2.*q.y-t)
           + .031*cos(5.*q.y-3.*q.x+t) - ripple
           - .12*exp(-6.*dot(p-touch,p-touch));
    }

    float band(float x, float w) { return w*w/(x*x+w*w); }

    void main() {
      float t = time*.67;
      vec2 p = uv;
      float r = surface(p,t);
      float edge = 1.-smoothstep(.992,1.004,r);
      float halo = exp(-9.*abs(r-1.));
      if (r > 1.01) {
        gl_FragColor=vec4(mix(vec3(.09,.62,1.),vec3(.45,.13,1.),smoothstep(-.5,.6,p.x)), .48*halo*(1.-smoothstep(1.18,1.34,length(p))));
        return;
      }
      vec2 e = vec2(.004,0.);
      float z = sqrt(max(.001,1.-r*r));
      vec2 slope = (vec2(surface(p+e.xy,t),surface(p+e.yx,t))-r)/e.x;
      vec3 n = normalize(vec3(slope*r,z));
      vec3 v = vec3(0.,0.,-1.);
      vec3 refl = reflect(v,n);
      vec3 bend = refract(v,n,.71);
      vec2 q = currents(p + .34*bend.xy + .13*refl.xy, t*.83);
      float angle = atan(q.y,q.x);
      float d = length(q);
      float stria = d+.105*sin(4.*angle+t+1.3*sin(q.x*4.)) + .035*sin(13.*q.y-t);
      float m = smoothstep(.25,.88,r);
      vec3 ice = vec3(.06,.8,1.);
      vec3 violet = vec3(.51,.16,1.);
      vec3 blue = vec3(.065,.25,1.);
      vec3 pink = vec3(1.,.32,.86);
      float side = smoothstep(-.84,.9,p.x-p.y*.53+.3*sin(t+q.y*3.));
      vec3 hue = mix(ice,violet,side);
      vec3 col = vec3(.016,.043,.18) + blue*(.2+.19*sin(4.*q.y-3.*q.x+t));
      col += hue*(.15+.28*side+.17*cos(stria*9.+t))*m;
      // Nested highlights and dispersion on the refracted folds.
      float f = stria-.72-.082*sin(angle*3.-t);
      col += (1.-side)*ice*(.51*band(f,.068)+.65*band(f-.024,.009));
      col += mix(blue,pink,side)*(.66*band(f+.09,.04)+.49*band(f+.14,.008));
      col += hue*.24*band(f+.19,.017);
      col += (.68+.25*sin(angle*6.+t))*hue*m*band(refl.z+.19,.21);
      float fres = pow(1.-n.z,2.);
      col += (hue+vec3(.12))*fres*1.35;
      float ridge = refl.y+.45*sin(3.*refl.x+1.1*t);
      col += m*mix(ice,pink,side)*(.42*band(ridge-.25,.11)+.48*band(ridge-.3,.024));
      col += vec3(.70,.94,1.)*pow(max(0.,dot(refl,normalize(vec3(-.67,.72,.05)))),16.)*.96;
      col += vec3(1.,.67,.94)*pow(max(0.,dot(refl,normalize(vec3(.74,-.67,-.13)))),23.);
      col += vec3(.72,.91,1.)*(.66*band(r-.978,.012)+.45*band(r-.92+.04*sin(angle*3.+t),.009));
      col += .25*hue*band(r-.87,.012);
      col *= .69+.31*smoothstep(.17,.63,r);
      gl_FragColor = vec4(col, mix(.48*halo,1.,edge));
    }`;

  const program = gl.createProgram();
  for (const [type, code] of [[gl.VERTEX_SHADER,vertex], [gl.FRAGMENT_SHADER,fragment]]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, code);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    gl.deleteProgram(program);
    return null;
  }
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);
  const pos = gl.getAttribLocation(program,'position');
  gl.enableVertexAttribArray(pos);
  gl.vertexAttribPointer(pos,2,gl.FLOAT,false,0,0);
  const clock = gl.getUniformLocation(program,'time');
  const touch = gl.getUniformLocation(program,'touch');
  const wave = gl.getUniformLocation(program,'wave');
  return (t, pointer, splash) => {
    gl.viewport(0,0,canvas.width,canvas.height);
    gl.uniform1f(clock,t);
    gl.uniform2f(touch,pointer.x,pointer.y);
    gl.uniform3f(wave,splash.x,splash.y,Math.min(6,t-splash.start));
    gl.drawArrays(gl.TRIANGLES,0,3);
  };
}

// Layer the sky separately so pointer interaction and stars work without WebGL.
function createSky(canvas) {
  const ctx = canvas.getContext('2d');
  if (!ctx) return () => {};
  const stars = Array.from({length:175}, () => ({
    u: Math.random(), v: Math.random(), phase:Math.random()*6.28, size:Math.random()**3*1.65+.35
  }));
  let color;
  let step;
  return (t, pointer, splash, width, height) => {
    ctx.setTransform(canvas.width/width,0,0,canvas.height/height,0,0);
    ctx.clearRect(0,0,width,height);
    if (!color || step !== width) {
      color = ctx.createLinearGradient(0,0,width,0);
      color.addColorStop(0,'#527bff');
      color.addColorStop(.13,'#385fe249');
      color.addColorStop(.32,'#2278ff46');
      color.addColorStop(.51,'#1bdfff');
      color.addColorStop(.68,'#5162ff');
      color.addColorStop(.86,'#ab64ff');
      color.addColorStop(1,'#42f3ff');
      step = width;
    }
    ctx.fillStyle='#caeeff';
    for (const s of stars) {
      const sx=(s.u*width+t*(s.size+1.2))%width;
      const sy=s.v*height+5*Math.sin(t*.35+s.phase);
      const dx=sx-pointer.u*width, dy=sy-pointer.v*height;
      const pull=pointer.force*Math.max(0,1-(dx*dx+dy*dy)/32000)**2;
      const x=sx-(dx*.48+dy*.34)*pull;
      const y=sy-(dy*.48-dx*.34)*pull;
      ctx.globalAlpha=(.55+.36*Math.sin(s.phase+t*.93))*(width>740 && x<width*.42 ? .37 : 1);
      ctx.beginPath();
      ctx.arc(x,y,s.size+pull*1.6,0,6.29);
      ctx.fill();
      if (s.size>1.82) {
        ctx.fillRect(x-.45,y-6,1,12);
        ctx.fillRect(x-6,y-.45,12,1);
      }
    }
    // Fast streaks cross the sky at different intervals.
    ctx.globalAlpha=1;
    for (let i=0;i<3;i++) {
      const age=((t+3.62*i)%10.8)/1.85;
      if (age>=1) continue;
      const x=width*(.67+.19*i-age*.35), y=height*(.01+age*.42+.085*i);
      const trail=ctx.createLinearGradient(x,y,x+98,y-47);
      trail.addColorStop(0,'#e2ffff');
      trail.addColorStop(.14,'#6ccfffaa');
      trail.addColorStop(1,'#765bff00');
      ctx.globalAlpha=Math.sin(Math.PI*age)*.82;
      ctx.strokeStyle=trail;
      ctx.lineWidth=1.4;
      ctx.beginPath();
      ctx.moveTo(x,y);
      ctx.lineTo(x+98,y-47);
      ctx.stroke();
    }
    const horizon=width<=740 ? .82 : .64;
    ctx.strokeStyle=color;
    const age=t-splash.start;
    const count=width<=740?19:31;
    const span=Math.min(height,width*.52);
    for (let j=0; j<count; j++) {
      const f=j/(count-1);
      ctx.beginPath();
      for (let x=-5; x<=width+12; x+=9) {
        const u=x/width;
        const pull=pointer.force*Math.exp(-30*(u-pointer.u)**2);
        const ripple=age<2?Math.sin((u-splash.u)*18-age*6)*Math.exp(-7*Math.abs(Math.abs(u-splash.u)-age*.43)-age*2):0;
        const y=height*horizon+span*(
            .19*Math.sin(5.55*u+t*.32+f*.63) +
            .10*Math.sin(10*u-t*.45+f*2.9) +
            .052*Math.cos(14*u+t*.58+f*.82) +
            .13*(f-.5)+.12*ripple) + pull*(pointer.v-horizon)*height*.38;
        ctx.lineTo(x,y);
      }
      ctx.globalAlpha=.12+.25*Math.pow(f,5);
      ctx.lineWidth=.85;
      ctx.stroke();
      if (j===count-1 || j===4) {
        ctx.globalAlpha=.055;
        ctx.lineWidth=13;
        ctx.stroke();
      }
    }
    ctx.globalAlpha=1;
  };
}

// A bounded, transparent drawing surface follows the mouse or a single finger. Keep it
// independent of the hero animation so it also works below the fold.
function createPointerWake(onDrag) {
  const layer = document.createElement('canvas');
  layer.className = 'pointer-wake';
  layer.setAttribute('aria-hidden', 'true');
  layer.hidden = true;
  const ctx = layer.getContext('2d');
  if (!ctx) return () => {};

  const coarse = matchMedia('(pointer: coarse)').matches;
  const radius = coarse ? 200 : 280;
  const scale = Math.min(devicePixelRatio, coarse ? 1.15 : 1.5);
  layer.width = layer.height = Math.round(radius * 2 * scale);
  layer.style.width = layer.style.height = radius * 2 + 'px';
  ctx.setTransform(scale, 0, 0, scale, radius*scale, radius*scale);
  const tau = Math.PI * 2;
  const path = Array.from({length: 21}, () => ({x:0, y:0}));
  const head = path[0];
  const rings = [];
  const base = '#63eaff';
  let enabled = false, frame = 0, last = 0, moved = 0;
  let over = null, tint = base, interactive = false;
  let dx = 0, dy = 0;
  let finger = null, touchStyle = false, released = null;
  let pendingTouch = null;

  function reset() {
    cancelAnimationFrame(frame);
    frame = 0;
    finger = pendingTouch = released = null;
    touchStyle = false;
    layer.hidden = true;
    rings.length = 0;
    over = null;
    tint = base;
    interactive = false;
  }

  function arc(x, y, r, color, width, alpha, start=0, length=tau) {
    ctx.beginPath();
    ctx.arc(x,y,r,start,start+length);
    ctx.globalAlpha=alpha;
    ctx.lineWidth=width;
    ctx.strokeStyle=color;
    ctx.stroke();
  }

  function ribbon(t, opacity) {
    // Re-sample the damped chain on its normals. Two fine strands wrap
    // around the widening core, then collapse into the pointer at rest.
    const tail = path[path.length-1];
    const tx = tail.x-head.x, ty = tail.y-head.y;
    const length = Math.hypot(tx,ty);
    if (length < 2) return;
    const width = Math.min(1,length/90);
    // Compress the wake inside the drawing surface on fast sweeps.
    const extent = Math.min(1,(radius-42)/length);
    const color = ctx.createLinearGradient(0,0,tx*extent,ty*extent);
    color.addColorStop(0,'#efffff');
    color.addColorStop(.15,tint);
    color.addColorStop(.54,'#8584ffbc');
    color.addColorStop(1,'#be5cff00');
    ctx.lineCap='round';
    ctx.lineJoin='round';
    ctx.strokeStyle=color;
    const points = path.map((p,i) => {
      const next = path[Math.min(i+1,path.length-1)];
      const a = Math.atan2(next.y-p.y,next.x-p.x);
      const fraction = i/(path.length-1);
      const ripple = Math.sin(fraction*Math.PI)*width;
      const sway = ripple*(8+5*Math.cos(9*fraction-t*.009));
      const cx=p.x-head.x, cy=p.y-head.y;
      const k=Math.min(extent,(radius-42)/(Math.hypot(cx,cy)||1));
      return {x:cx*k,y:cy*k,nx:-Math.sin(a)*sway,ny:Math.cos(a)*sway};
    });
    for (const side of [0,1,-1]) {
      ctx.beginPath();
      for (let i=0; i<points.length; i++) {
        const p=points[i];
        const offset=side*Math.cos(i*.34-t*.006+side*.62);
        ctx.lineTo(p.x+p.nx*offset,p.y+p.ny*offset);
      }
      if (!side) {
        ctx.globalAlpha=.15*opacity;
        ctx.lineWidth=14*width;
        ctx.stroke();
      }
      ctx.globalAlpha=(side ? .68 : .88)*opacity;
      ctx.lineWidth=side ? 1.15 : 2.3;
      ctx.stroke();
    }
    ctx.fillStyle=tint;
    for (let i=3;i<points.length;i+=3) {
      const p=points[i];
      const k=Math.sin(i*13.41+t*.003)*1.7;
      ctx.globalAlpha=opacity*width*(1-i/points.length);
      ctx.beginPath();
      ctx.arc(p.x+p.nx*k,p.y+p.ny*k,1.3+(i%2)*.8,0,tau);
      ctx.fill();
    }
  }

  function draw(now) {
    frame=0;
    // Sample at most once per rendered frame. Touch targets stay pinned to
    // the first element during scrolling, so hit-test the current position.
    if (pendingTouch) {
      const {x,y,pressed}=pendingTouch;
      pendingTouch=null;
      place(x,y,document.elementFromPoint(x,y),pressed,true);
    }
    const elapsed=Math.max(0,now-moved);
    const fade=Math.min(1,(1000-elapsed)/560,
      released===null ? 1 : 1-(now-released)/380);
    if (fade<=0) {
      layer.hidden=true;
      rings.length=0;
      return;
    }
    const dt=Math.max(1,Math.min(now-last,50));
    last=now;
    // Small substeps keep the trail length similar at 60 and 120 Hz.
    const steps=Math.ceil(dt/8);
    const follow=1-Math.exp(-dt/(steps*12));
    for (let step=0;step<steps;step++) {
      for (let i=1;i<path.length;i++) {
        const p=path[i], prev=path[i-1];
        p.x+=(prev.x-p.x)*follow;
        p.y+=(prev.y-p.y)*follow;
      }
    }
    dx*=Math.exp(-dt/105);
    dy*=Math.exp(-dt/105);
    ctx.clearRect(-radius,-radius,radius*2,radius*2);
    const glow=ctx.createRadialGradient(0,0,2,0,0,126);
    glow.addColorStop(0,tint+'52');
    glow.addColorStop(.21,tint+'26');
    glow.addColorStop(.64,tint+'0d');
    glow.addColorStop(1,tint+'00');
    ctx.globalAlpha=fade;
    ctx.fillStyle=glow;
    ctx.fillRect(-126,-126,252,252);
    ribbon(now,fade);
    ctx.save();
    ctx.rotate(Math.atan2(dy,dx));
    const stretch=Math.min(touchStyle ? .34 : .55,Math.hypot(dx,dy)*.018);
    ctx.scale(1+stretch,1-stretch*.48);
    // Keep the rim visible beyond the finger pad.
    const size=touchStyle ? 28 : (interactive ? 20 : 13);
    arc(0,0,size,tint,1,.52*fade);
    arc(0,0,size,'#dbffff',1.65,.85*fade,-2.7,1.12);
    arc(0,0,size+4,tint,1,.48*fade,.4,1.4);
    ctx.restore();
    for (const ring of rings) {
      const age=Math.max(0,(now-ring.time)/620);
      if (age>=1) continue;
      const x=ring.x-head.x, y=ring.y-head.y;
      const r=6+88*(1-(1-age)**3);
      arc(x,y,r,ring.color,1.8,(1-age)**2);
      arc(x,y,r*.76,'#b3bfff',1,.65*(1-age)**2);
    }
    frame=requestAnimationFrame(draw);
  }

  function place(x,y,target,pressed,touch) {
    const hit=target?.closest('a,button,summary,.hash');
    if (hit!==over) {
      over=hit;
      const module=hit?.closest('[data-module]');
      const beam=module && getComputedStyle(module).getPropertyValue('--beam').trim();
      tint=/^#[a-f\d]{6}$/i.test(beam) ? beam : base;
      interactive=!!hit;
    }
    if (!touch && over?.matches('.btn,.satellite,.module,.hash,summary')) {
      const rect=over.getBoundingClientRect();
      const u=(x-rect.left)/rect.width, v=(y-rect.top)/rect.height;
      over.style.setProperty('--x',u*100+'%');
      over.style.setProperty('--y',v*100+'%');
      if (over.matches('.module,.satellite')) {
        over.style.setProperty('--rx',(v-.5)*-9+'deg');
        over.style.setProperty('--ry',(u-.5)*10+'deg');
      }
    }
    if (layer.hidden || Math.hypot(x-head.x,y-head.y)>radius*.84) {
      for (const p of path) { p.x=x; p.y=y; }
      dx=dy=0;
    }
    dx=dx*.55+(x-head.x);
    dy=dy*.55+(y-head.y);
    head.x=x;
    head.y=y;
    moved=performance.now();
    if (pressed) {
      if (rings.length===3) rings.shift();
      rings.push({x,y,time:moved,color:tint});
    }
    layer.style.transform='translate3d('+(x-radius)+'px,'+(y-radius)+'px,0)';
    layer.hidden=false;
  }

  function trackMouse(event) {
    if (!enabled || event.pointerType!=='mouse' || finger!==null) return;
    if (touchStyle) reset();
    place(event.clientX,event.clientY,event.target,
      event.type==='pointerdown' && event.button===0,false);
    if (!frame) {
      last=moved;
      draw(moved);
    }
  }

  // Native scrolling cancels Pointer Events. Passive Touch Events continue
  // to supply coordinates without capturing input or delaying native actions.
  function trackTouch(event) {
    if (!enabled) return;
    if (event.touches.length!==1) {
      reset();
      return;
    }
    const point=event.touches[0];
    const first=event.type==='touchstart';
    if (first) {
      reset();
      finger=point.identifier;
      touchStyle=true;
    }
    // A pinch never resumes the trail midway through the same gesture.
    if (point.identifier!==finger) return;
    if (!first) onDrag();
    pendingTouch={x:point.clientX,y:point.clientY,pressed:first || !!pendingTouch?.pressed};
    if (!frame) {
      last=performance.now();
      frame=requestAnimationFrame(draw);
    }
  }

  function endTouch(event) {
    if (finger===null) return;
    if (event.type==='touchcancel' || event.touches.length) {
      reset();
      return;
    }
    const end=event.changedTouches[0];
    if (end?.identifier===finger && frame) {
      pendingTouch={x:end.clientX,y:end.clientY,pressed:!!pendingTouch?.pressed};
    }
    finger=null;
    released=performance.now();
  }

  const passive={passive:true};
  document.addEventListener('pointermove',trackMouse,passive);
  document.addEventListener('pointerdown',trackMouse,passive);
  const leaveMouse=event=>{ if (event.pointerType==='mouse') reset(); };
  document.addEventListener('pointercancel',leaveMouse,passive);
  document.documentElement.addEventListener('pointerleave',leaveMouse,passive);
  document.addEventListener('touchstart',trackTouch,passive);
  document.addEventListener('touchmove',trackTouch,passive);
  document.addEventListener('touchend',endTouch,passive);
  document.addEventListener('touchcancel',endTouch,passive);
  window.addEventListener('blur',reset);
  window.addEventListener('pagehide',reset);
  document.addEventListener('keydown',reset);
  return (active,dialog) => {
    enabled=active;
    const host=dialog || document.body;
    if (!active || layer.parentElement!==host) reset();
    // A native modal lives above the document stacking context.
    if (active && layer.parentElement!==host) host.append(layer);
  };
}

function activateLiquid() {
  const hero=document.querySelector('.hero,.offer');
  const liquid=hero.querySelector('.liquid');
  const canvas=liquid.querySelector('canvas');
  const sky=hero.querySelector('.stream');
  const control=document.querySelector('.motion');
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  let paused=reduced.matches;
  try { paused ||= localStorage.getItem('omnora-still')==='true'; } catch {}
  let running=false, visible=true;
  let frame=0, last=0, time=0;
  let width, height;
  const pointer={u:.5,v:.5,x:3,y:3,force:0};
  const target={...pointer};
  const splash={x:0,y:0,u:0,start:-10};
  const drawSky=createSky(sky);
  let dragUntil=0;
  const wake=createPointerWake(()=>{ dragUntil=performance.now()+180; });
  let glass=canvas.clientWidth ? createGlass(canvas) : null;

  function paint() {
    drawSky(time,pointer,splash,width,height);
    if (glass && canvas.width) {
      glass(time,pointer,splash);
      liquid.classList.add('lit');
    }
  }
  function resize() {
    width=hero.clientWidth;
    height=hero.clientHeight;
    if (!width || !height) return;
    const scale=Math.min(devicePixelRatio,1.5,1800/width);
    sky.width=Math.round(width*scale);
    sky.height=Math.round(height*scale);
    const size=Math.min(660,Math.round(liquid.clientWidth*Math.min(2,devicePixelRatio*1.18)));
    if (size && !canvas.width && !glass) glass=createGlass(canvas);
    canvas.width=canvas.height=size;
    paint();
  }
  function animate(now) {
    frame=requestAnimationFrame(animate);
    // During a swipe prioritize scrolling and the small fingertip canvas.
    if (now-last<1000/(now<dragUntil ? 12 : 32)) return;
    const dt=Math.min((now-last)*.001,.06);
    last=now;
    time+=dt;
    for (const key of Object.keys(pointer)) {
      pointer[key]+=(target[key]-pointer[key])*(1-Math.exp(-dt*7));
    }
    paint();
  }
  function update() {
    const label=paused?'开启动效':'暂停动效';
    control.title=label;
    control.setAttribute('aria-label',label);
    document.documentElement.classList.toggle('still',paused);
    document.documentElement.classList.toggle('motion-opt-in',!paused && reduced.matches);
    const modal=document.querySelector('dialog[open]');
    wake(!paused && !document.hidden, modal);
    running=!paused && visible && !document.hidden && !modal;
    hero.classList.toggle('asleep',!running);
    cancelAnimationFrame(frame);
    if (running) {
      last=performance.now();
      frame=requestAnimationFrame(animate);
    }
  }
  function locate(e) {
    if (!running) return;
    const r=hero.getBoundingClientRect();
    const c=liquid.getBoundingClientRect();
    target.u=(e.clientX-r.left)/width;
    target.v=(e.clientY-r.top)/height;
    target.force=1;
    if (!c.width) return;
    target.x=((e.clientX-c.left)/c.width-.5)*2.68;
    target.y=(.5-(e.clientY-c.top)/c.height)*2.68;
  }
  hero.addEventListener('pointermove',locate,{passive:true});
  hero.addEventListener('pointerdown',e=>{
    if (!running || !e.isPrimary) return;
    locate(e);
    const k=Math.max(1,Math.hypot(target.x,target.y)/.93);
    Object.assign(splash,{x:target.x/k,y:target.y/k,u:target.u,start:time});
  },{passive:true});
  hero.addEventListener('pointerleave',()=>Object.assign(target,{force:0,x:3,y:3}));
  const previewImage=document.querySelector('.showcase figure img');
  if (previewImage) {
    previewImage.addEventListener('load',()=>previewImage.classList.add('reveal'));
    previewImage.addEventListener('animationend',()=>previewImage.classList.remove('reveal'));
  }
  control.hidden=false;
  control.addEventListener('click',()=>{
    paused=!paused;
    try { localStorage.setItem('omnora-still',String(paused)); } catch {}
    update();
  });
  reduced.addEventListener('change',e=>{
    paused=e.matches;
    try { paused ||= localStorage.getItem('omnora-still')==='true'; } catch {}
    update();
  });
  canvas.addEventListener('webglcontextlost',e=>{
    e.preventDefault();
    glass=null;
    liquid.classList.remove('lit');
  });
  canvas.addEventListener('webglcontextrestored',()=>{
    glass=createGlass(canvas);
    resize();
  });
  document.addEventListener('visibilitychange',update);
  new MutationObserver(update).observe(hero.parentElement,{subtree:true,attributes:true,attributeFilter:['open']});
  new IntersectionObserver(([entry])=>{
    visible=entry.isIntersecting;
    update();
  }).observe(hero);
  new ResizeObserver(resize).observe(hero);
  resize();
  update();
}
activateLiquid();
