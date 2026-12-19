// Static cubemap viewer. Coordinates match scripts/panorama/build.py.
(() => {
  const find = s => document.querySelector('#scene ' + s);
  const page = document.getElementById('scene');
  const eye = find('#tour-eye');
  const list = find('#tour-list');
  const views = find('#tour-views');
  const links = find('#tour-links');
  const spinButton = find('#tour-spin');
  const message = find('#tour-message');
  const lighting = find('.segments');
  const compact = matchMedia('(max-width:900px),(max-height:540px)');
  const rad = Math.PI / 180;
  const directions = ['front','right','back','left','up','down'];
  const titles = {dumbo_bridge_view:'DUMBO Bridge View', beforeshutter_arena:'BeforeShutter Arena', hachiko_shibuya:'Hachiko Shibuya'};
  const label = key => titles[key] || key.replaceAll('_',' ').replace(/\b\w/g, c => c.toUpperCase());
  const clamp = (x, lo, hi) => Math.max(lo,Math.min(hi,x));
  // The Pages build points both viewers at the same static asset origin.
  const root = document.currentScript.dataset.panoramaRoot || 'panoramas/';
  window.panoramaRoot = root;
  const folder = (id, time, view) => root + [id,time,view].join('/') + '/';
  const versionTag = start => start.revision ? '?v=' + start.revision : '';
  let catalog, current, active = false, indexRequest, pending, frame, timer;
  let yaw, pitch, fov, focal, zoom, rotation;
  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
  const pointers = new Map();
  // Share decoded JPEGs across viewpoints, including quick day/night switches.
  // A 768px HD tile is 2.25 MiB. Bound retained pixels independently of HTTP caching.
  const cache = new Map();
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
      thumb.dataset.src = folder(id,info.default,'default') + 'thumb.jpg' + versionTag(info.conditions[info.default].default);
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

  function stopLoading() {
    clearTimeout(timer);
    timer = 0;
    cancelAnimationFrame(frame);
    frame = 0;
    if (!current) return;
    rotate(false);
    current.controller.abort();
    for (const request of current.loading.values()) request.abort();
    current.jobs = [];
    clearTimeout(current.refresh);
    cancelFade();
    pointers.clear();
  }

  // Reuse the list image without issuing another request or showing a
  // different lighting preset when the user is comparing day and night.
  function showThumbnail(cube) {
    if (cube.view !== 'default' || cube.time !== catalog[cube.id].default) return;
    const image = list.querySelector('[data-scene="' + CSS.escape(cube.id) + '"] img');
    const show = () => {
      if (!image.naturalWidth || !pending || current !== cube) return;
      const preview = document.createElement('canvas');
      preview.className = 'tour-preview';
      preview.width = image.naturalWidth;
      preview.height = image.naturalHeight;
      preview.getContext('2d').drawImage(image,0,0);
      eye.replaceChildren(preview);
    };
    if (image.naturalWidth) show();
    else image.addEventListener('load',show,{once:true,signal:cube.controller.signal});
  }

  function visit(id, time=catalog[id].default, view='default', keep=false) {
    // Keep a manual pause when comparing viewpoints or lighting in one scene.
    const entering = !current || current.id !== id || current.controller.signal.aborted;
    const autoRotate = entering ? !reducedMotion.matches : Boolean(rotation);
    stopLoading();
    zoom = null;
    pending = true;
    rotate(autoRotate);
    message.textContent = 'Loading panorama…';
    const path = folder(id,time,view);
    const start = catalog[id].conditions[time][view];
    const world = document.createElement('canvas');
    world.className = 'tour-world';
    world.dataset.path = path;
    const cube = current = {id,time,view,path,world,start,faces:{}, needed:new Set(),
      baseLoading:new Set(),controller:new AbortController(),loading:new Map(),jobs:[],nextLoad:0};
    cube.top = [6,8].includes(start.maxTiles) ? start.maxTiles : 4;
    // Local 6×6 tiles and standard 4×4 tiles align on a 12-cell grid.
    // Packed HD has the same resolution with just four tiles per edge.
    cube.packed = start.hdTileSize === cube.top * 128 && cube.top > 4;
    cube.grid = cube.packed ? 4 : cube.top === 6 ? 12 : cube.top;
    cube.levels = cube.top > 4 ? [1,2,4,cube.top] : [1,2,4];
    for (const face of directions) {
      const url = baseURL(cube,face);
      if (cache.has(url)) cube.faces[face] = touch(url,cache.get(url));
    }
    if (!keep && !directions.every(face => cube.faces[face])) showThumbnail(cube);
    controls();
    links.hidden = true;
    if (location.hash.startsWith('#scene/')) {
      history.replaceState(history.state, '', `#scene/${id}/${time}`);
    }
    if (!keep) reset();
    else draw();
  }

  function baseURL(cube,face) {
    return cube.path + face + '.jpg' + versionTag(cube.start);
  }

  async function loadFace(cube,face,priority) {
    if (cube.faces[face] || cube.baseLoading.has(face)) return;
    cube.baseLoading.add(face);
    const {signal} = cube.controller;
    try {
      cube.faces[face] = await loadPixels(baseURL(cube,face),signal,priority);
      if (!signal.aborted && cube.needed.delete(face) && !cube.needed.size) draw();
    } catch {
      // A missing back face must never discard a usable front view.
      if (!signal.aborted && cube.needed.has(face)) {
        failure(() => {
          message.textContent = 'Loading panorama…';
          draw();
        });
      }
    } finally {
      cube.baseLoading.delete(face);
    }
  }

  function touch(url, data) {
    cache.delete(url);
    cache.set(url,data);
    return data;
  }

  async function loadPixels(url,signal,priority='auto') {
    if (cache.has(url)) return touch(url,cache.get(url));
    const response = await fetch(url,{signal,priority});
    if (!response.ok) throw Error(response.status);
    const bitmap = await createImageBitmap(await response.blob());
    try {
      signal.throwIfAborted();
      const data = pixels(bitmap);
      cacheBytes += data.byteLength;
      while (cacheBytes > cacheLimit) {
        const oldest = cache.keys().next().value;
        cacheBytes -= cache.get(oldest).byteLength;
        cache.delete(oldest);
      }
      cache.set(url,data);
      return data;
    } finally {
      bitmap.close();
    }
  }

  function pixels(img) {
    const buffer = document.createElement('canvas');
    buffer.width = buffer.height = img.width;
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

  function tileCount(n) {
    return current.packed && n === current.top ? 4 : n;
  }

  function tileURL(face,n,x,y) {
    const tag = tileCount(n) === n ? n : 'hd';
    return current.path + [face,tag,x,y].join('-') + '.jpg' + versionTag(current.start);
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
      data:faces[face], url:null, scale:1/(2*grid), size:256, distance:Infinity
    }));
    for (const n of levels) {
      const count = tileCount(n), span = grid/count;
      for (let y=0; y<count; y++) for (let x=0; x<count; x++) {
        const url = tileURL(face,n,x,y);
        const data = cache.get(url);
        if (!data) continue;
        for (let j=0; j<span; j++) for (let i=0; i<span; i++) {
          const cell = map[(y*span+j)*grid+x*span+i];
          cell.data = data;
          cell.url = url;
          cell.scale = n/grid;
          cell.size = n*512/count;
        }
      }
    }
    return map;
  }

  function sample(map,grid,x,y) {
    const {data,scale,size} = map[(y>>9)*grid+(x>>9)];
    return data[((y*scale|0)%size)*size+((x*scale|0)%size)];
  }

  // The homepage and full viewer use identical bearings and tile orientation.
  function project(output,width,height,maps,grid,yaw,pitch,step,moving,collect) {
    const edge = grid*512;
    let missing = 0;
    const sy = Math.sin(yaw*rad), cy = Math.cos(yaw*rad);
    const sp = Math.sin(pitch*rad), cp = Math.cos(pitch*rad);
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
        if (!maps[face]) {
          missing |= 1 << face;
          continue;
        }
        const map = maps[face];
        const tx = clamp((1+u/depth)*edge/2,0,edge-.001);
        const ty = clamp((1+v/depth)*edge/2,0,edge-.001);
        const cell = map[(ty>>9)*grid+(tx>>9)];
        if (collect) cell.distance = Math.min(cell.distance,dx*dx+dy*dy);
        const {data,scale,size:rowSize} = cell;
        if (moving) {
          output[index++] = data[((ty*scale|0)%rowSize)*rowSize+((tx*scale|0)%rowSize)];
        } else {
          // Bilinear weights in the selected tile's native pixel coordinates.
          const last = edge*scale-1;
          const px = clamp(tx*scale-.5,0,last), py = clamp(ty*scale-.5,0,last);
          const x0 = px|0, y0 = py|0;
          const fx = ((px-x0)*256)|0, fy = ((py-y0)*256)|0;
          const col = x0%rowSize, line = y0%rowSize;
          if (col+1 < rowSize && line+1 < rowSize) {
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
    return missing;
  }

  // Load a bounded set of tiles only when the inline tour enters the viewport.
  window.previewPanorama = async (path,start,grid,signal) => {
    const maps = await Promise.all(directions.map(face => Promise.all(
      Array.from({length:grid*grid},async (_,i) => {
        const file = [face,grid,i%grid,Math.floor(i/grid)].join('-')+'.jpg';
        const data = await loadPixels(path+file+versionTag(start),signal);
        return {data,scale:1,size:512};
      })
    )));
    let buffer,output;
    return (canvas,yaw,pitch,focal,moving) => {
      const w = canvas.clientWidth, h = canvas.clientHeight;
      const factor = Math.min(devicePixelRatio,Math.sqrt((moving?420000:1300000)/(w*h)));
      const width = Math.max(1,Math.round(w*factor)), height = Math.max(1,Math.round(h*factor));
      const ctx = canvas.getContext('2d',{alpha:false});
      if (!buffer || buffer.width!==width || buffer.height!==height) {
        canvas.width=width;
        canvas.height=height;
        buffer=ctx.createImageData(width,height);
        output=new Uint32Array(buffer.data.buffer);
      }
      project(output,width,height,maps,grid,yaw,pitch,1/(factor*focal),moving,false);
      ctx.putImageData(buffer,0,0);
    };
  };

  // A ray through every output pixel avoids gaps along cube edges. During motion
  // cap the pixel count, then redraw at display resolution when the view settles.
  function paint(moving,collect=false) {
    if (!active || !current || !focal) return;
    const {world,grid} = current;
    const w = eye.clientWidth, h = eye.clientHeight;
    if (!w || !h) return;
    const budget = moving ? motionPixels : level() > 4 ? 4000000 : 2250000;
    const factor = Math.min(moving ? 1 : devicePixelRatio, Math.sqrt(budget/(w*h)));
    const width = Math.max(1,Math.round(w*factor)), height = Math.max(1,Math.round(h*factor));
    const ctx = world.getContext('2d',{alpha:false});
    const buffer = ctx.createImageData(width,height);
    const output = new Uint32Array(buffer.data.buffer);
    const maps = directions.map(face => current.faces[face] ? faceMap(face) : null);
    // Bilinear sampling prevents fine details from shimmering during slow pans.
    const missing = project(output,width,height,maps,grid,yaw,pitch,1/(factor*focal),moving && !rotation?.start,collect);
    // Use the actual projected rays, including thin slivers at cube seams.
    // Keep the previous complete frame until every visible face is ready.
    if (missing) {
      current.jobs = [];
      current.needed = new Set(directions.filter((_,i) => missing & (1 << i)));
      for (const face of current.needed) loadFace(current,face,'high');
      return false;
    }
    if (world.width !== width || world.height !== height) {
      world.width = width;
      world.height = height;
    }
    ctx.putImageData(buffer,0,0);
    current.needed.clear();
    if (message.textContent) message.textContent = '';
    const first = pending;
    if (first) {
      pending = false;
      eye.replaceChildren(world);
      links.hidden = false;
      if (rotation) rotate(true, 2000);
    }
    if (collect) requestVisible(maps);
    if (first) for (const face of directions) loadFace(current,face,'low');
    return true;
  }

  // Only request uncovered cells that actually contributed to the viewport.
  function requestVisible(maps) {
    const grid = current.grid, n = level(), span = grid/tileCount(n);
    const jobs = new Map();
    for (const [face,map] of maps.entries()) {
      if (!map) continue;
      for (const [i,cell] of map.entries()) {
        if (cell.distance === Infinity) continue;
        if (cell.url) touch(cell.url,cell.data);
        if (cell.scale >= n/grid) continue;
        const url = tileURL(directions[face],n,Math.floor(i%grid/span),Math.floor(i/grid/span));
        jobs.set(url,Math.min(cell.distance,jobs.get(url) ?? Infinity));
      }
    }
    for (const [url,request] of current.loading) {
      if (!jobs.has(url)) request.abort();
    }
    current.jobs = [...jobs.keys()].filter(url => !current.loading.has(url))
      .sort((a,b) => jobs.get(a)-jobs.get(b));
    pump(current);
  }

  function pump(cube) {
    while (active && current === cube && !pending && cube.loading.size < 3 && cube.jobs.length) {
      const url = cube.jobs.shift();
      const request = new AbortController();
      cube.loading.set(url,request);
      loadPixels(url,request.signal).then(() => {
        if (request.signal.aborted) return;
        cube.dirty = true;
        if (!cube.refresh && !cube.fade) {
          cube.refresh = setTimeout(() => {
            cube.refresh = 0;
            if (active && current === cube && !timer && !frame && cube.dirty) reveal(cube);
          },40);
        }
      }).catch(() => {
        // Cancellation or a failed tile leaves the best cached fallback visible.
      }).finally(() => {cube.loading.delete(url); pump(cube)});
    }
  }

  function cancelFade() {
    if (!current.fade) return;
    current.fade.effect.target.remove();
    current.fade.cancel();
    current.fade = null;
  }

  // Fade a snapshot over newly resolved tiles. The projection stays fixed
  // during the transition, so only the changed pixels visibly blend.
  function reveal(cube,collect=false) {
    const animate = cube.dirty && !reducedMotion.matches;
    cube.dirty = false;
    const previous = animate ? document.createElement('canvas') : null;
    if (previous) {
      previous.className = 'tour-fade';
      previous.width = cube.world.width;
      previous.height = cube.world.height;
      previous.getContext('2d').drawImage(cube.world,0,0);
    }
    if (!paint(false,collect) || !previous) return;
    eye.append(previous);
    const fade = cube.fade = previous.animate({opacity:[1,0]},{duration:200,easing:'ease-out'});
    fade.onfinish = () => {
      previous.remove();
      if (cube.fade !== fade) return;
      cube.fade = null;
      if (cube.dirty && current === cube && active && !timer && !frame) reveal(cube);
    };
  }

  function detail() {
    timer = 0;
    if (active && current && !pending) reveal(current,true);
  }

  // Use the same rectilinear projection as paint(). Store the cursor ray in
  // world space so it stays fixed through every frame, even at high pitch.
  function zoomAt(e) {
    e.preventDefault();
    if (!current || pending || !e.deltaY) return;
    if (rotation) rotate(false);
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

  // The delay starts after the first complete panorama, never on the thumbnail.
  function rotate(enable, delay=0) {
    clearTimeout(rotation?.timer);
    rotation = enable ? {} : null;
    spinButton.setAttribute('aria-pressed', String(enable));
    spinButton.title = enable ? 'Pause rotation' : 'Start rotation';
    if (!enable || pending || document.hidden) return;
    rotation.timer = setTimeout(() => {
      rotation.start = rotation.last = performance.now();
      draw();
    }, delay);
  }

  spinButton.onclick = () => rotate(!rotation);
  document.addEventListener('visibilitychange', () => {
    if (rotation) rotate(true, 2000);
  });
  reducedMotion.addEventListener('change', () => rotate(false));

  function advanceRotation(now) {
    const dt = Math.min(now-rotation.last, 100);
    const t = clamp((now-rotation.start)/1600,0,1);
    const speed = 2.5*t*t*(3-2*t); // degrees per second
    yaw = (yaw + speed*dt/1000)%360;
    rotation.last = now;
  }

  function draw() {
    if (!active || !current || frame) return;
    cancelFade();
    frame = requestAnimationFrame(now => {
      frame = 0;
      if (!active) return;
      if (zoom) updateZoom(now);
      const w = eye.clientWidth, h = eye.clientHeight;
      focal = Math.max(w,h)/(2*Math.tan(fov/2*rad));
      if (rotation?.start) {
        if (now-rotation.last < 30) return draw();
        advanceRotation(now);
      }
      // Start fetching during a turn, but skip intermediate zoom levels.
      const collect = !zoom && now >= current.nextLoad;
      const started = performance.now();
      if (!collect && !rotation?.start) current.jobs = [];
      if (!paint(true,collect)) return;
      if (collect) current.nextLoad = now+110;
      current.world.dataset.view = [yaw,pitch,fov].join(',');
      current.dirty = false;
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
      if (zoom || rotation?.start) draw();
      else timer = setTimeout(detail,80);
    });
  }

  function reset() {
    if (!current) return;
    if (!pending) rotate(false);
    zoom = null;
    yaw = current.start.yaw;
    pitch = current.start.pitch;
    fov = clamp(current.start.hfov,45,100);
    draw();
  }
  function move(dx,dy,scale=1) {
    if (!current) return;
    if (rotation) rotate(false);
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
    if (rotation) rotate(false);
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

  window.sceneTour = async (show, scene, time) => {
    active = show;
    indexRequest?.abort();
    if (!show) {
      zoom = null;
      stopLoading();
      if (document.fullscreenElement === page) document.exitFullscreen();
      return;
    }
    if (!catalog) {
      indexRequest = new AbortController();
      const {signal} = indexRequest;
      try {
        const response = await fetch(root+'index.json', {cache:'no-cache',signal});
        if (!response.ok) throw Error(response.status);
        const data = await response.json();
        if (signal.aborted) return;
        catalog = data;
        populate();
      } catch {
        if (!signal.aborted) failure(() => window.sceneTour(true, scene, time));
        return;
      }
    }
    if (scene && !Object.hasOwn(catalog, scene)) {
      // An obsolete bookmark must never open an unrelated scene.
      stopLoading();
      current = null;
      pending = false;
      eye.replaceChildren();
      links.replaceChildren();
      views.replaceChildren();
      lighting.hidden = true;
      for (const b of list.children) b.setAttribute('aria-pressed', 'false');
      find('#tour-name').textContent = '';
      find('#tour-code').textContent = '';
      find('#tour-hint').textContent = '';
      message.textContent = 'Scene unavailable. Choose a scene from the list.';
      panel(true);
      return;
    }
    if (scene) {
      if (compact.matches) panel(false);
      const info = catalog[scene];
      const preview = document.getElementById('open-view');
      if (preview.dataset.view && preview.hash === location.hash) {
        const pose = JSON.parse(preview.dataset.view);
        delete preview.dataset.view;
        if (info.conditions[time]?.[pose.view]) {
          yaw = pose.yaw;
          pitch = pose.pitch;
          fov = compact.matches ? 78 : 92;
          return visit(scene,time,pose.view,true);
        }
      }
      return visit(scene, Object.hasOwn(info.conditions, time) ? time : info.default);
    }
    if (!current) return visit(catalog.record_shop ? 'record_shop' : Object.keys(catalog)[0]);
    if (current.controller.signal.aborted) return visit(current.id,current.time,current.view,true);
    draw();
  };
})();

