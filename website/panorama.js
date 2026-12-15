// Static cubemap viewer. Coordinates match scripts/panorama/build.py.
(() => {
  const find = s => document.querySelector('#scene ' + s);
  const page = document.getElementById('scene');
  const eye = find('#tour-eye');
  const list = find('#tour-list');
  const views = find('#tour-views');
  const links = find('#tour-links');
  const message = find('#tour-message');
  const lighting = find('.segments');
  const compact = matchMedia('(max-width:900px),(max-height:540px)');
  const rad = Math.PI / 180;
  const directions = ['front','right','back','left','up','down'];
  const titles = {beforeshutter_arena:'BeforeShutter Arena', hachiko_shibuya:'Hachiko Shibuya'};
  const label = key => titles[key] || key.replaceAll('_',' ').replace(/\b\w/g, c => c.toUpperCase());
  const clamp = (x, lo, hi) => Math.max(lo,Math.min(hi,x));
  const folder = (id, time, view) => 'panoramas/' + [id,time,view].join('/') + '/';
  let catalog, current, active = false, token = 0, pending, frame, timer;
  let yaw, pitch, fov, focal, zoom;
  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
  const pointers = new Map();
  // Share decoded JPEGs across viewpoints, including quick day/night switches.
  // A full tile is 1 MiB. Bound retained pixels independently of HTTP caching.
  const cache = new Map(), decoding = new Map();
  const cacheLimit = (compact.matches || navigator.deviceMemory <= 4 ? 32 : 64)*1024*1024;
  let cacheBytes = 0, motionPixels = 440000, renderTime = 0, motionFrames = 0;

  function button(parent, text, click) {
    const b = document.createElement('button');
    b.textContent = text;
    b.onclick = click;
    parent.append(b);
    return b;
  }

  function panel(open) {
    page.classList.toggle('folded', !open);
    find('#tour-stage').inert = open && compact.matches;
  }
  compact.addEventListener('change', () => panel(!compact.matches));
  panel(!compact.matches);
  find('#tour-close').onclick = () => {panel(false); find('#tour-open').focus()};
  find('#tour-open').onclick = () => {panel(true); find('#tour-close').focus()};
  page.addEventListener('keydown', e => {
    if (e.key === 'Escape' && !page.classList.contains('folded')) find('#tour-close').click();
  });

  function populate() {
    list.replaceChildren();
    const thumbnails = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        const img = entry.target;
        img.src = img.dataset.src;
        thumbnails.unobserve(img);
      }
    }, {root:list, rootMargin:'100px 0px'});
    for (const id of Object.keys(catalog).sort((a,b) => Number(b==='record_shop') - Number(a==='record_shop') || a.localeCompare(b))) {
      const info = catalog[id];
      const count = Object.keys(info.conditions[info.default]).length;
      const option = button(list, '', () => {
        if (compact.matches) panel(false);
        if (id !== current?.id || pending) visit(id);
      });
      option.dataset.scene = id;
      const thumb = new Image();
      thumb.loading = 'lazy';
      thumb.alt = '';
      thumb.fetchPriority = 'low';
      thumb.dataset.src = folder(id,info.default,'default') + 'thumb.jpg';
      const name = document.createElement('span');
      name.textContent = label(id);
      const caption = document.createElement('small');
      caption.textContent = count + (count === 1 ? ' view' : ' views') +
        (info.conditions.night && info.conditions.day ? ' · Day & night' : '');
      name.append(caption);
      option.append(thumb, name);
      thumbnails.observe(thumb);
    }
    const search = find('#tour-search');
    search.hidden = list.childElementCount < 6;
    const labelCount = find('.tour-label');
    const empty = find('#tour-empty');
    const normalize = text => text.toLowerCase().replace(/[_\s]+/g,'');
    search.oninput = () => {
      let count = 0;
      const query = normalize(search.value);
      for (const b of list.children) {
        b.hidden = !normalize(label(b.dataset.scene)).includes(query);
        if (!b.hidden) count++;
      }
      labelCount.textContent = '360° previews · ' + (query ? count + ' / ' : '') + list.childElementCount;
      empty.hidden = count > 0;
      list.scrollTop = 0;
    };
    search.oninput();
  }

  function controls() {
    const {id,time,view,start} = current;
    const info = catalog[id];
    find('#tour-name').textContent = label(id);
    for (const b of list.children) b.setAttribute('aria-pressed', b.dataset.scene === id);
    lighting.hidden = !(info.conditions.day && info.conditions.night);
    for (const b of lighting.children) {
      const t = b.title.toLowerCase();
      b.setAttribute('aria-pressed', t === time);
      b.onclick = () => visit(id,t,view,true);
    }
    views.replaceChildren();
    for (const key of Object.keys(info.conditions[time])) {
      const b = button(views, label(key), () => visit(id,time,key));
      b.setAttribute('aria-pressed', key === view);
      if (key === view) views.scrollLeft = b.offsetLeft - (views.clientWidth - b.offsetWidth)/2;
    }
    views.hidden = views.childElementCount === 1;
    links.replaceChildren();
    for (const key of Object.keys(start.links)) {
      const b = button(links,'', () => visit(id,time,key));
      b.dataset.target = key;
      const name = document.createElement('span');
      name.textContent = label(key);
      b.append(name,document.createElement('i'));
      b.setAttribute('aria-label','Move to ' + label(key));
    }
    const params = ['"' + id + '"','actor=None','initial_viewport="' + view + '"'];
    if (time !== 'authored') params.push('lighting_condition="' + time + '"');
    find('#tour-code').textContent = 'from physbooth import PhysBooth\n\nwith PhysBooth(\n    ' +
      params.join(',\n    ') + ',\n) as env:\n    view = env.reset()';
    find('#tour-hint').textContent = matchMedia('(pointer:coarse)').matches ?
      'Swipe to look around · Pinch to zoom' : 'Drag to look around · Scroll to zoom';
  }

  function failure(retry) {
    message.textContent = 'Could not load this view.';
    button(message,'Retry',retry);
  }

  async function visit(id, time=catalog[id].default, view='default', keep=false) {
    const version = ++token;
    zoom = null;
    pending = true;
    clearTimeout(timer);
    message.textContent = 'Loading panorama…';
    const path = folder(id,time,view);
    const world = document.createElement('canvas');
    world.className = 'tour-world';
    const faces = {};
    try {
      // A complete low-resolution cube prevents blank areas during a fast turn.
      await Promise.all(directions.map(async key => {
        faces[key] = await loadPixels(path + key + '.jpg');
      }));
    } catch {
      if (version === token) {
        pending = false;
        failure(() => visit(id,time,view,keep));
      }
      return;
    }
    if (version !== token) return;
    current = {id,time,view,path,world,faces,start:catalog[id].conditions[time][view], loading:new Set(), jobs:[], nextLoad:0};
    current.top = [6,8].includes(current.start.maxTiles) ? current.start.maxTiles : 4;
    // Use a common subdivision so 4×4 and 6×6 tile edges both align.
    current.grid = current.top === 6 ? 12 : current.top;
    current.levels = current.top > 4 ? [1,2,4,current.top] : [1,2,4];
    pending = false;
    world.dataset.path = path;
    eye.replaceChildren(world);
    message.textContent = '';
    controls();
    if (!keep) reset();
    else draw();
  }

  function touch(url, data) {
    cache.delete(url);
    cache.set(url,data);
    return data;
  }

  async function loadPixels(url) {
    if (cache.has(url)) return touch(url,cache.get(url));
    if (decoding.has(url)) return decoding.get(url);
    const img = new Image();
    img.src = url;
    const task = img.decode().then(() => {
      const data = pixels(img);
      cacheBytes += data.byteLength;
      while (cacheBytes > cacheLimit) {
        const oldest = cache.keys().next().value;
        cacheBytes -= cache.get(oldest).byteLength;
        cache.delete(oldest);
      }
      cache.set(url,data);
      return data;
    }).finally(() => decoding.delete(url));
    decoding.set(url,task);
    return task;
  }

  function pixels(img) {
    const buffer = document.createElement('canvas');
    buffer.width = buffer.height = img.naturalWidth;
    const ctx = buffer.getContext('2d');
    ctx.drawImage(img,0,0);
    return new Uint32Array(ctx.getImageData(0,0,buffer.width,buffer.height).data.buffer);
  }

  function level() {
    if (navigator.connection?.saveData) return 1;
    // Only fetch the extra tier for a close view at sufficient display density.
    // A wide desktop or high-DPI screen alone must not trigger an HD download.
    if (current.top > 4 && fov <= 42 && focal*devicePixelRatio > 1250) return current.top;
    return focal > 710 ? 4 : focal > 350 ? 2 : 1;
  }

  function tileURL(face,n,x,y) {
    return current.path + [face,n,x,y].join('-') + '.jpg';
  }

  // Interpolate between adjacent samples at rest, including along tile borders.
  function mix(a,b,t) {
    const rb = 0xff00ff, g = 0xff00;
    return 0xff000000 | ((((a&rb)*(256-t)+(b&rb)*t)>>>8)&rb) |
      ((((a&g)*(256-t)+(b&g)*t)>>>8)&g);
  }
  // Each cell points to the sharpest cached tile covering it. The grid
  // counts subdivisions, not pixels. One tile can span several cells.
  function faceMap(face) {
    const {grid,levels,faces} = current;
    const map = Array.from({length:grid*grid}, () => ({
      data:faces[face], url:null, scale:1/(2*grid), mask:255, distance:Infinity
    }));
    for (const n of levels) {
      const span = grid/n;
      for (let y=0; y<n; y++) for (let x=0; x<n; x++) {
        const url = tileURL(face,n,x,y);
        const data = cache.get(url);
        if (!data) continue;
        for (let j=0; j<span; j++) for (let i=0; i<span; i++) {
          const cell = map[(y*span+j)*grid+x*span+i];
          cell.data = data;
          cell.url = url;
          cell.scale = n/grid;
          cell.mask = 511;
        }
      }
    }
    return map;
  }

  function sample(map,grid,x,y) {
    const {data,scale,mask} = map[(y>>9)*grid+(x>>9)];
    return data[((y*scale)&mask)*(mask+1)+((x*scale)&mask)];
  }

  // A ray through every output pixel avoids gaps along cube edges. During motion
  // cap the pixel count, then redraw at display resolution when the view settles.
  function paint(moving,collect=false) {
    if (!active || !current || !focal) return;
    const {world,grid} = current;
    const edge = grid*512;
    const w = eye.clientWidth, h = eye.clientHeight;
    if (!w || !h) return;
    const budget = moving ? motionPixels : level() > 4 ? 4000000 : 2250000;
    const factor = Math.min(moving ? 1 : devicePixelRatio, Math.sqrt(budget/(w*h)));
    const width = Math.max(1,Math.round(w*factor)), height = Math.max(1,Math.round(h*factor));
    if (world.width !== width || world.height !== height) {
      world.width = width;
      world.height = height;
    }
    const ctx = world.getContext('2d',{alpha:false});
    const buffer = ctx.createImageData(width,height);
    const output = new Uint32Array(buffer.data.buffer);
    const maps = directions.map(faceMap);
    const sy = Math.sin(yaw*rad), cy = Math.cos(yaw*rad);
    const sp = Math.sin(pitch*rad), cp = Math.cos(pitch*rad);
    const step = 1/(factor*focal);
    let index = 0;
    for (let row=0;row<height;row++) {
      const dy = (height/2-row-.5)*step;
      const z = sp + dy*cp, forward = cp - dy*sp, az = Math.abs(z);
      let dx = (.5-width/2)*step;
      for (let col=0;col<width;col++,dx+=step) {
        const x = dx*cy+forward*sy, y = forward*cy-dx*sy;
        const ax = Math.abs(x), ay = Math.abs(y);
        let face,u,v,depth;
        if (az >= ax && az >= ay) {
          face = z>0 ? 4 : 5; u = x; v = z>0 ? y : -y; depth = az;
        } else if (ay >= ax) {
          face = y>0 ? 0 : 2; u = y>0 ? x : -x; v = -z; depth = ay;
        } else {
          face = x>0 ? 1 : 3; u = x>0 ? -y : y; v = -z; depth = ax;
        }
        const map = maps[face];
        const tx = clamp((1+u/depth)*edge/2,0,edge-.001);
        const ty = clamp((1+v/depth)*edge/2,0,edge-.001);
        const cell = map[(ty>>9)*grid+(tx>>9)];
        if (collect) cell.distance = Math.min(cell.distance,dx*dx+dy*dy);
        const {data,scale,mask} = cell;
        const rowSize = mask+1;
        if (moving) {
          output[index++] = data[((ty*scale)&mask)*rowSize+((tx*scale)&mask)];
        } else {
          // Bilinear weights in the selected tile's native pixel coordinates.
          const last = edge*scale-1;
          const px = clamp(tx*scale-.5,0,last), py = clamp(ty*scale-.5,0,last);
          const x0 = px|0, y0 = py|0;
          const fx = ((px-x0)*256)|0, fy = ((py-y0)*256)|0;
          const col = x0&mask, line = y0&mask;
          if (col < mask && line < mask) {
            const i = line*rowSize+col;
            output[index++] = mix(mix(data[i],data[i+1],fx),mix(data[i+rowSize],data[i+rowSize+1],fx),fy);
          } else {
            // At a seam the neighbour may still be at a different resolution.
            const x = (x0+.5)/scale, y = (y0+.5)/scale;
            const x1 = (Math.min(x0+1,last)+.5)/scale, y1 = (Math.min(y0+1,last)+.5)/scale;
            output[index++] = mix(mix(sample(map,grid,x,y),sample(map,grid,x1,y),fx),
              mix(sample(map,grid,x,y1),sample(map,grid,x1,y1),fx),fy);
          }
        }
      }
    }
    ctx.putImageData(buffer,0,0);
    if (collect) requestVisible(maps);
  }

  // Only request uncovered cells that actually contributed to the viewport.
  function requestVisible(maps) {
    const grid = current.grid, n = level(), span = grid/n;
    const jobs = new Map();
    for (const [face,map] of maps.entries()) {
      for (const [i,cell] of map.entries()) {
        if (cell.distance === Infinity) continue;
        if (cell.url) touch(cell.url,cell.data);
        if (cell.scale >= n/grid) continue;
        const url = tileURL(directions[face],n,Math.floor(i%grid/span),Math.floor(i/grid/span));
        if (!current.loading.has(url)) jobs.set(url,Math.min(cell.distance,jobs.get(url) ?? Infinity));
      }
    }
    current.jobs = [...jobs.keys()].sort((a,b) => jobs.get(a)-jobs.get(b));
    pump(current);
  }

  function pump(cube) {
    while (active && current === cube && !pending && cube.loading.size < 3 && cube.jobs.length) {
      const url = cube.jobs.shift();
      cube.loading.add(url);
      loadPixels(url).then(() => {
        if (current !== cube || cube.refresh) return;
        cube.refresh = setTimeout(() => {
          cube.refresh = 0;
          if (active && cube === current && !frame && !timer) paint(false);
        },50);
      }).catch(() => {
        // Keep the best cached fallback. Retry on the next interaction.
      }).finally(() => {cube.loading.delete(url); pump(cube)});
    }
  }

  function detail() {
    timer = 0;
    if (active && current && !pending) paint(false,true);
  }

  // Use the same rectilinear projection as paint(). Store the cursor ray in
  // world space so it stays fixed through every frame, even at high pitch.
  function zoomAt(e) {
    e.preventDefault();
    if (!current || pending || !e.deltaY) return;
    const rect = eye.getBoundingClientRect();
    const size = Math.max(rect.width,rect.height);
    if (!size) return;
    const scale = Math.exp(clamp(e.deltaY*(e.deltaMode ? .025 : .0018),-.4,.4));
    const target = clamp((zoom?.target ?? fov)*scale,25,108);
    if (target === (zoom?.target ?? fov)) return;

    const u = (2*(e.clientX-rect.left)-rect.width)/size;
    const v = (rect.height-2*(e.clientY-rect.top))/size;
    const t = Math.tan(fov*rad/2);
    const x = u*t, y = v*t, a = pitch*rad;
    const forward = Math.cos(a)-y*Math.sin(a);
    zoom = {
      start:performance.now(), from:fov, target, u, v,
      azimuth:yaw*rad+Math.atan2(x,forward),
      z:(Math.sin(a)+y*Math.cos(a))/Math.hypot(1,x,y),
      behind:forward < 0
    };
    draw();
  }

  function updateZoom(now) {
    const {start,from,target,u,v,azimuth,z,behind} = zoom;
    const progress = reducedMotion.matches ? 1 : clamp((now-start)/200,0,1);
    fov = target+(from-target)*(1-progress)**3;
    const t = Math.tan(fov*rad/2), x = u*t, y = v*t;
    // Solve for pitch first, retaining the same side of the pole. Some rays
    // near the zenith or nadir are unreachable without rolling the camera.
    const sine = clamp(z*Math.hypot(1,x,y)/Math.hypot(1,y),-1,1);
    const angle = Math.asin(sine);
    const tilt = behind ? Math.sign(sine)*Math.PI-angle : angle;
    pitch = clamp((tilt-Math.atan(y))/rad,-89,89);
    const forward = Math.cos(pitch*rad)-y*Math.sin(pitch*rad);
    if (x !== 0) yaw = ((azimuth-Math.atan2(x,forward))/rad)%360;
    if (progress === 1) zoom = null;
  }

  function draw() {
    if (!active || !current || frame) return;
    frame = requestAnimationFrame(now => {
      frame = 0;
      if (!active) return;
      if (zoom) updateZoom(now);
      const w = eye.clientWidth, h = eye.clientHeight;
      focal = Math.max(w,h)/(2*Math.tan(fov/2*rad));
      current.world.dataset.view = [yaw,pitch,fov].join(',');
      // Start fetching during a turn, but skip intermediate zoom levels.
      const collect = !pending && !zoom && now >= current.nextLoad;
      const started = performance.now();
      if (collect) current.nextLoad = now+110;
      else current.jobs = [];
      paint(true,collect);
      // Adapt over several frames so a single slow decode or resize does
      // not keep changing the canvas resolution during a gesture.
      renderTime += performance.now()-started;
      if (++motionFrames === 6) {
        if (renderTime/6 > 19) motionPixels = Math.max(220000,motionPixels*.75);
        else if (renderTime/6 < 10) motionPixels = Math.min(800000,motionPixels*1.25);
        renderTime = motionFrames = 0;
      }
      const a = pitch*rad;
      const placed = [];
      for (const b of links.children) {
        const target = current.start.links[b.dataset.target];
        const az = (target.yaw-yaw)*rad, el = target.pitch*rad;
        const forward = Math.cos(az)*Math.cos(el);
        const depth = forward*Math.cos(a) + Math.sin(el)*Math.sin(a);
        const x = w/2 + focal*Math.sin(az)*Math.cos(el)/depth;
        const y = h/2 - focal*(Math.sin(el)*Math.cos(a)-forward*Math.sin(a))/depth;
        b.hidden = depth <= 0 || x<54 || x>w-54 || y<94 || y>h-105 ||
          placed.some(([u,v]) => Math.abs(x-u)<126 && Math.abs(y-v)<68);
        if (!b.hidden) {
          b.style.left = x+'px';
          b.style.top = y+'px';
          placed.push([x,y]);
        }
      }
      clearTimeout(timer);
      if (zoom) draw();
      else timer = setTimeout(detail,80);
    });
  }

  function reset() {
    if (!current) return;
    zoom = null;
    yaw = current.start.yaw;
    pitch = current.start.pitch;
    fov = clamp(current.start.hfov,45,100);
    draw();
  }
  function move(dx,dy,scale=1) {
    if (!current) return;
    zoom = null;
    yaw = (yaw+dx)%360;
    pitch = clamp(pitch+dy,-89,89);
    fov = clamp(fov*scale,25,108);
    draw();
  }
  const distance = ([a,b]) => Math.hypot(a.clientX-b.clientX,a.clientY-b.clientY);
  eye.onpointerdown = e => {
    if (!current || e.button || pointers.size >= 2) return;
    zoom = null;
    eye.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId,e);
  };
  eye.onpointermove = e => {
    const prev = pointers.get(e.pointerId);
    if (!prev || !focal) return;
    const before = pointers.size === 2 ? distance([...pointers.values()]) : 0;
    pointers.set(e.pointerId,e);
    if (before) move(0,0,before/Math.max(distance([...pointers.values()]),1));
    else move((prev.clientX-e.clientX)/(focal*rad), (e.clientY-prev.clientY)/(focal*rad));
  };
  eye.onlostpointercapture = e => {
    pointers.delete(e.pointerId);
    if (!pointers.size) draw();
  };
  eye.addEventListener('wheel', zoomAt, {passive:false});
  links.addEventListener('wheel', zoomAt, {passive:false});
  eye.onkeydown = e => {
    const steps = {ArrowRight:[5,0],ArrowLeft:[-5,0],ArrowUp:[0,5],ArrowDown:[0,-5],
      '+':[0,0,.8],'=':[0,0,.8],'-':[0,0,1.25]};
    if (Object.hasOwn(steps,e.key)) {e.preventDefault(); move(...steps[e.key])}
    if (e.key === 'Home') reset();
  };
  find('#tour-reset').onclick = reset;
  find('#tour-in').onclick = () => move(0,0,.8);
  find('#tour-out').onclick = () => move(0,0,1.25);
  const full = find('#tour-full');
  full.hidden = !document.fullscreenEnabled;
  full.onclick = () => document.fullscreenElement ? document.exitFullscreen() : page.requestFullscreen();
  document.addEventListener('fullscreenchange', () => {
    full.title = document.fullscreenElement ? 'Exit fullscreen' : 'Fullscreen';
    full.setAttribute('aria-label',full.title);
  });
  new ResizeObserver(draw).observe(eye);

  window.sceneTour = async show => {
    active = show;
    const version = ++token;
    if (!show) {
      zoom = null;
      clearTimeout(timer);
      if (document.fullscreenElement === page) document.exitFullscreen();
      return;
    }
    if (current) {
      pending = false;
      message.textContent = '';
      draw();
      return;
    }
    try {
      const response = await fetch('panoramas/index.json', {cache:'no-cache'});
      if (!response.ok) throw Error(response.status);
      const data = await response.json();
      if (version !== token) return;
      catalog = data;
      populate();
      visit(catalog.record_shop ? 'record_shop' : Object.keys(catalog)[0]);
    } catch {
      if (version === token) failure(() => window.sceneTour(true));
    }
  };
})();

