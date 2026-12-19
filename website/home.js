// Recorded observations from the Python example in #session.
async function initReplay() {
  const log = one('#actions-log');
  const control = one('#run-loop');
  const caption = one('#loop-caption');
  const panel = one('.loop-view');
  const route = one('.loop-route');
  const outgoing = route.querySelector('.command');
  const incoming = route.querySelector('.response');
  const readings = one('.loop-data');
  let move, forwardClip;
  let timer, pulse, index = 0, version = 0, playing = false;

  const data = await fetch('assets/metroloop/camera.json?v=metroLight2').then(r => r.json());
  // Show the selected compensation in aperture priority and the meter in manual.
  const meter = i => {
    const shot = data[i];
    const ev = shot.mode === 'M' ? shot.meter : (shot.compensation ?? 0);
    return ev.toFixed(2).replace('-','−')+' EV';
  };
  const shutter = i => '1/'+Math.round(1/data[i].shutter)+' s';
  const steps = [
    ['Observe','32 mm · front', 'Front view', 'Auto · '+shutter(0),
      'Start face-on with the camera in aperture priority.'],
    ['Stage','set_pose · wave', 'Pose XBot', 'Auto · '+shutter(1),
      'XBot shifts its weight and waves toward the train.'],
    ['Frame','21 mm · low angle', 'Move to side', 'Auto · '+shutter(2),
      'Keep detail in the station sign. With only the overhead lights, XBot’s back falls into shadow.'],
    ['Light','set_light · key + rim', 'Add two lights', 'Auto · '+shutter(3),
      'Warm light picks out XBot’s shoulder. At '+shutter(3)+' the train doors are still distinct.'],
    ['Capture','M · 1/8 s · shoot()', 'Slow shutter', 'Manual · '+shutter(4),
      'The train streaks past the still figure. Compare '+shutter(3)+' with '+shutter(4)+'.']
  ];
  const last = steps.length-1;
  const timeScale = .75;
  const hold = 1750 * timeScale;
  const buttons = steps.map(([title,call],i) => {
    const button = document.createElement('button');
    button.innerHTML = '<span>0'+(i+1)+'</span><b>'+title+'</b><code>'+call+'</code>';
    button.onclick = async () => {
      pause();
      pulse?.cancel();
      pulse = null;
      if (await loadFrame(i)) show(i);
    };
    return button;
  });
  const images = [panel.querySelector('img')];

  // Keep the previous layers visible until the incoming still is opaque.
  function dissolve(next, duration = 560) {
    const old = [...panel.querySelectorAll('img,video')].filter(layer => layer !== next);
    if (!old.length) return;
    old.forEach(layer => layer.setAttribute('aria-hidden','true'));
    next.removeAttribute('aria-hidden');
    readings.before(next);
    const fade = next.animate({opacity:[0,1]}, {duration:reduced.matches ? 0 : duration, easing:motionCurve});
    fade.onfinish = () => {
      if (next === readings.previousElementSibling) old.forEach(layer => layer.remove());
    };
  }

  // Only the Stage / Frame pair changes viewpoint. Both clips follow the
  // same rendered camera path so selecting Stage from Frame also works.
  function orbitClip(back) {
    const clip = document.createElement('video');
    clip.preload = 'auto';
    clip.muted = true;
    clip.playsInline = true;
    clip.defaultPlaybackRate = clip.playbackRate = 1 / timeScale;
    clip.setAttribute('aria-hidden','true');
    clip.style.opacity = '0';
    clip.src = 'assets/metroloop/' + (back ? 'return' : 'orbit') + '.webm?v=metroLight2';
    return clip;
  }

  function orbit(next, back) {
    const clip = back ? orbitClip(true) : forwardClip || orbitClip(false);
    forwardClip = null;
    let loadTimer;
    readings.before(clip);
    function finish() {
      if (move?.clip !== clip) return;
      clearTimeout(loadTimer);
      move = null;
      clip.pause();
      dissolve(next, clip.ended ? 160 : 560);
      if (playing) timer = setTimeout(advance, hold);
    }
    clip.onplaying = () => {
      if (move?.clip !== clip) return;
      clearTimeout(loadTimer);
      if (clip.style.opacity === '0') {
        clip.style.opacity = '1';
        clip.animate({opacity:[0,1]}, {duration:130});
      }
    };
    clip.onended = clip.onerror = finish;
    clip.onwaiting = () => {
      if (!clip.paused && move?.clip === clip) {
        clearTimeout(loadTimer);
        loadTimer = setTimeout(finish, 2500);
      }
    };
    move = {
      clip,
      play() {
        clearTimeout(loadTimer);
        loadTimer = setTimeout(finish, 2500);
        clip.play().catch(error => {
          if (error.name !== 'AbortError') finish();
        });
      },
      pause() {
        clearTimeout(loadTimer);
        clip.pause();
      }
    };
    move.play();
  }

  function pause() {
    playing = false;
    clearTimeout(timer);
    pulse?.pause();
    move?.pause();
    control.textContent = index===last ? 'Replay' : 'Play';
    control.setAttribute('aria-pressed','false');
  }

  function show(i) {
    version++;
    pulse = null;
    const from = index;
    index = i;
    const next = images[i];
    const turn = (playing && from===1 && i===2) || (from===2 && i===1);
    if (turn && !move && !reduced.matches && !navigator.connection?.saveData) {
      orbit(next, i===1);
    } else if (move || from!==i) {
      move = null;
      dissolve(next);
    }
    const m = data[i];
    const settings = [m.mode,shutter(i),'f/'+m.aperture,'ISO '+m.iso,m.mm+' mm',meter(i)];
    settings.forEach((text,j) => {
      const field = readings.children[j] || readings.appendChild(document.createElement('span'));
      updateReadout(field, text);
    });
    route.dataset.phase = 'ready';
    outgoing.querySelector('span').textContent = steps[i][2];
    incoming.querySelector('span').textContent = steps[i][3];
    caption.textContent = steps[i][4];
    buttons.forEach((b,j) => {
      b.classList.toggle('upcoming', j > i);
      b.setAttribute('aria-pressed',String(j===i));
    });
    one('#loop-count').textContent = '0'+(i+1)+' / 0'+steps.length;
    if (!playing) control.textContent = i===last ? 'Replay' : 'Play';
    else if (i===last) timer = setTimeout(() => show(0), replayDelay);
    else if (!move) timer = setTimeout(advance, hold);
  }

  // Each pulse is a playback clock as well as a visual cue. Pause freezes
  // the transfer, and reduced motion keeps the two phases without travel.
  function send(lane,phase,text,done) {
    lane.querySelector('span').textContent = text;
    route.dataset.phase = phase;
    const frames = reduced.matches ? [{opacity:0},{opacity:0}] :
      [{left:'0%',opacity:0},{opacity:1,offset:.15},{opacity:1,offset:.85},{left:'100%',opacity:0}];
    pulse = lane.querySelector('i').animate(frames,{duration:740 * timeScale,easing:motionCurve});
    if (!playing) pulse.pause();
    const current = pulse;
    pulse.onfinish = () => {
      if (pulse!==current) return;
      pulse = null;
      done();
    };
  }

  // A direct jump can request a frame that playback has never visited.
  async function loadFrame(i) {
    const request = ++version;
    if (images[i]) return true;
    const next = new Image(1296,864);
    next.src = 'assets/metroloop/'+data[i].frame+'.jpg?v=metroLight2';
    next.alt = steps[i][4];
    try {
      await next.decode();
    } catch {
      if (request===version) {
        pause();
        caption.textContent = 'Could not load this frame. Select the step to retry.';
      }
      return false;
    }
    if (version!==request) return false;
    images[i] = next;
    return true;
  }

  async function advance() {
    const i = index+1;
    if (!await loadFrame(i) || !playing) return;
    if (i===1 && !forwardClip && !reduced.matches && !navigator.connection?.saveData) {
      forwardClip = orbitClip(false);
    }
    incoming.querySelector('span').textContent = '';
    send(outgoing,'sending',steps[i][2],()=>{
      send(incoming,'returning',steps[i][3],()=>show(i));
    });
  }

  log.replaceChildren(...buttons);
  show(0);
  stopOutside(one('.loop'), pause, .05);
  control.disabled = false;
  control.onclick = () => {
    if (playing) return pause();
    playing = true;
    control.textContent = 'Pause';
    control.setAttribute('aria-pressed','true');
    if (move) move.play();
    else if (pulse) pulse.play();
    else if (index===last) show(0);
    else advance();
  };

  playOnceInView(panel, control, () => version);
}
initReplay().catch(() => { one('#loop-caption').textContent = 'Recording unavailable.'; });

// Use the panorama catalog's projected cube faces and viewpoint bearings.
// Keep the full-resolution progressive viewer on the Scene page.
function initSceneStrip() {
  const root = window.panoramaRoot;
  const additions = {moroccan_riad:'Moroccan Riad', vintage_natatorium:'Vintage Natatorium'};
  const titles = {...scenes, ...additions};
  const keys = ['moroccan_riad','record_shop','vintage_natatorium','hong_kong','kyoto_pagoda_street','amusement_park',
    'american_classroom','boutique_street','bakery_cafe','curved_staircase'];
  const strip = one('#scene-strip');
  const arrows = all('.scene-arrows button');
  const stage = one('#look'), markers = one('.markers'), spin = one('#spin');
  const positions = one('#positions'), status = one('.walk-status');
  const open = one('#open-view');
  const rad = Math.PI/180;
  const label = name => name.replaceAll('_',' ').replace(/\b\w/g,c=>c.toUpperCase());
  const world = one('.world');
  let catalog, current, yaw, pitch, focal, pointer, render, loader;
  let requested = 0, selected = keys[0], time = 'day', view = 'default';
  let visible = false, rotating = !reduced.matches, last = 0, rotationStart, animation;
  function draw() {
    if (!current || !stage.clientWidth) return;
    const w = stage.clientWidth, h = stage.clientHeight;
    focal = w/(2*Math.tan((w<580 ? 78 : 92)*rad/2));
    render(world,yaw,pitch,focal,rotating || Boolean(pointer));
    for (const b of markers.children) {
      const link = current.links[b.dataset.target];
      const a = (link.yaw-yaw)*rad, e = link.pitch*rad, t = pitch*rad;
      const f = Math.cos(a)*Math.cos(e);
      const z = f*Math.cos(t)+Math.sin(e)*Math.sin(t);
      const x = w/2+focal*Math.sin(a)*Math.cos(e)/z;
      const y = h/2-focal*(Math.sin(e)*Math.cos(t)-f*Math.sin(t))/z;
      b.hidden = z<=0 || x<70 || x>w-70 || y<22 || y>h-70;
      b.style.left = x+'px';
      b.style.top = y+'px';
    }
  }
  function animate(now) {
    if (last && now-last<32) { animation=requestAnimationFrame(animate); return; }
    if (!last) rotationStart = now;
    const speed = 1 - Math.max(0,1-(now-rotationStart)/950)**3;
    if (last) yaw = (yaw+Math.min(80,now-last)*.0028*speed)%360;
    last = now;
    draw();
    animation = requestAnimationFrame(animate);
  }
  function rotate(enable) {
    rotating = enable;
    cancelAnimationFrame(animation);
    last = 0;
    spin.textContent = enable ? 'Pause' : 'Rotate';
    spin.setAttribute('aria-pressed',String(enable));
    if (!enable && current) draw();
    if (enable && visible && status.hidden && !document.hidden) animation = requestAnimationFrame(animate);
  }
  spin.onclick = () => rotate(!rotating);
  document.addEventListener('visibilitychange',()=>rotate(rotating));
  reduced.addEventListener('change',()=>rotate(false));
  new ResizeObserver(draw).observe(stage);
  stage.onpointerdown = e => {
    if (e.button || !current) return;
    rotate(false);
    stage.setPointerCapture(e.pointerId);
    pointer = e;
  };
  stage.onlostpointercapture = () => { pointer=null; draw(); };
  stage.onpointermove = e => {
    if (pointer?.pointerId!==e.pointerId) return;
    yaw += (pointer.clientX-e.clientX)/(focal*rad);
    pitch = Math.max(-85,Math.min(85,pitch+(e.clientY-pointer.clientY)/(focal*rad)));
    pointer = e;
    draw();
  };
  stage.onkeydown = e => {
    if (!current || !['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home'].includes(e.key)) return;
    e.preventDefault();
    rotate(false);
    if (e.key==='Home') { yaw=current.yaw; pitch=current.pitch; }
    else {
      yaw += e.key==='ArrowLeft' ? -6 : e.key==='ArrowRight' ? 6 : 0;
      pitch = Math.max(-85,Math.min(85,pitch+(e.key==='ArrowUp'?6:e.key==='ArrowDown'?-6:0)));
    }
    draw();
  };
  function select(id, position='default', keep=false) {
    selected=id;
    view=position;
    if (!keep) rotating = !reduced.matches;
    cards.forEach((card,i)=>card.setAttribute('aria-pressed',String(id===keys[i])));
    load(keep);
  }
  async function load(keep=false) {
    const token = ++requested;
    status.textContent = 'Loading view…';
    status.hidden = false;
    rotate(rotating);
    markers.replaceChildren();
    positions.replaceChildren();
    open.href = '#scene/'+selected+'/'+time;
    try {
      if (!catalog) {
        catalog = await fetch(root+'index.json', {cache:'no-cache'}).then(r=>r.json());
        updateThumbnails();
        // Read live coverage while new scene tours are being published.
        let starts = 0, panoramas = 0;
        for (const entry of Object.values(catalog)) {
          starts += Object.keys(entry.conditions[entry.default]).length;
          for (const views of Object.values(entry.conditions)) panoramas += Object.keys(views).length;
        }
        one('#tour-totals').textContent = starts+' starting views  /  '+panoramas+' panoramas';
      }
      if (token!==requested) return;
      const views = catalog[selected].conditions[time];
      const start = views[view];
      const path = root+selected+'/'+time+'/'+view+'/';
      loader?.abort();
      loader = new AbortController();
      const n = stage.clientWidth>620 && !navigator.connection?.saveData ? 2:1;
      const next = await window.previewPanorama(path,start,n,loader.signal);
      if (token!==requested) return;
      if (!keep || !current) { yaw=start.yaw; pitch=start.pitch; }
      current=start;
      render=next;
      one('#view-name').textContent = titles[selected];
      status.hidden=true;
      for(const key of Object.keys(views)) {
        const b=document.createElement('button');
        b.textContent=key==='default' ? 'Main view' : label(key);
        b.setAttribute('aria-pressed',String(view===key));
        b.onclick=()=>select(selected,key);
        positions.append(b);
      }
      positions.hidden=positions.childElementCount<2;
      for(const key of Object.keys(start.links)) {
        const b=document.createElement('button');
        b.dataset.target=key;
        b.textContent='↗ '+(key==='default'?'Main view':label(key));
        b.onclick=()=>select(selected,key);
        markers.append(b);
      }
      if (rotating) rotate(true);
      else draw();
    } catch {
      if (token!==requested) return;
      status.textContent='Preview unavailable. ';
      const retry=document.createElement('button');
      retry.textContent='Retry';
      retry.onclick=()=>load(keep);
      status.append(retry);
    }
  }
  open.onclick = () => {
    if (current && status.hidden) open.dataset.view = JSON.stringify({view,yaw,pitch});
  };
  const cards = keys.map(key=>{
    const card = document.createElement('button');
    card.innerHTML='<span class="scene-thumb"><img loading="lazy" alt=""></span><span class="scene-caption">'+titles[key]+'</span>';
    card.setAttribute('aria-pressed',String(key===selected));
    card.onclick=()=>select(key);
    strip.append(card);
    return card;
  });
  function updateThumbnails() {
    cards.forEach((card,i)=>{
      const key = keys[i];
      const start = catalog?.[key]?.conditions[time]?.default;
      if (start) card.querySelector('img').src = root+key+'/'+time+'/default/thumb.jpg?v='+start.revision;
    });
  }
  buttonPair('.contact-head button',i=>{
    time=i?'night':'day';
    updateThumbnails();
    select(selected,view,true);
  });
  function updateArrows() {
    arrows[0].disabled=strip.scrollLeft<1;
    arrows[1].disabled=strip.scrollLeft+strip.clientWidth>=strip.scrollWidth-1;
  }
  arrows.forEach((b,i)=>b.onclick=()=>strip.scrollBy({
    left:(i?1:-1)*(cards[1].offsetLeft-cards[0].offsetLeft)*2,behavior:reduced.matches?'instant':'smooth'
  }));
  strip.addEventListener('scroll',updateArrows,{passive:true});
  new ResizeObserver(updateArrows).observe(strip);
  new IntersectionObserver(([entry])=>{
    visible=entry.isIntersecting;
    if (visible && !requested) load();
    rotate(rotating);
  },{threshold:0}).observe(stage);
}
initSceneStrip();


// The table compares documentation. The imaging example also shows native Blender output.
function initCapabilityMatrix() {
  const rows = all('#comparison [scope=row] button');
  const overview = one('#compare-imaging');
  const [crop, exposure] = all('.cap-exposure span');
  const preview = one('.cap-preview');
  const frame = preview.querySelector('.comparison');
  const range = frame.querySelector('input');
  const settings = all('.cap-settings button');
  const meter = frame.querySelector('.meter-view');
  const speed = meter.querySelector('.meter-speed');

  const focus = focusStudy.querySelector('.focus-view').cloneNode(true);
  const focusLabels = [...focus.querySelectorAll('.focus-point')].map(point =>
    (point.classList.contains('subject') ? 'XBot' : 'Boat') + ' · ' + point.dataset.distance + ' m');
  let focusIndex = 0;
  function setFocus(index) {
    focusIndex = index;
    setFocusView(focus,index);
    settings.forEach((button,i) => button.setAttribute('aria-pressed',String(i===index)));
  }
  bindFocusPoints(focus,setFocus);

  function setMeter(spot) {
    preview.dataset.meter = spot ? 'spot' : 'matrix';
    speed.textContent = spot ? '1/4 s' : '1/20 s';
    meter.setAttribute('aria-label', (spot ? 'Spot on face' : 'Matrix') + ', ' + speed.textContent +
      (spot ? '. Switch to matrix metering' : '. Spot meter the face'));
    settings.forEach((button,i) => button.setAttribute('aria-pressed',String(spot === (i===1))));
    frame.querySelectorAll(':scope > img').forEach((img,i) => img.setAttribute('aria-hidden',String(spot !== (i===0))));
  }
  meter.onclick = () => setMeter(preview.dataset.meter !== 'spot');
  const guide = preview.querySelector('a');
  let current = rows.find(button => button.getAttribute('aria-pressed') === 'true');
  const status = preview.querySelector('[role=status]');
  let tour, hover, pending, request = 0, interacted = false;

  function split(value) {
    range.value = value;
    frame.toggleAttribute('data-edge', value === 0 || value === 100);
    frame.style.setProperty('--split',value + '%');
    settings.forEach((button,i) => button.setAttribute('aria-pressed',value === (i ? 0 : 100)));
  }

  function stop() {
    ++request;
    pending = null;
    clearTimeout(tour);
    clearTimeout(hover);
    hover = null;
    stopSlide(range);
  }
  function pauseTour() {
    interacted = true;
    clearTimeout(tour);
  }
  function takeControl() {
    pauseTour();
    stop();
  }

  async function loadPhoto(source, label) {
    const image = new Image();
    image.alt = label;
    const version = source.startsWith('camera/lab-') ? 'matrix12b' :
      source.startsWith('reflections/dumbo-') ? 'wet1219' : source.startsWith('reflections/') ? 'reflections1' : 'isp1219';
    image.src = 'assets/' + source + '?v=' + version;
    try {
      await image.decode();
    } catch (error) {
      if (!source.endsWith('-small.jpg')) throw error;
      image.src = 'assets/' + source.replace('-small.jpg','.jpg') + '?v=isp1219';
      await image.decode();
    }
    return image;
  }

  async function show(button) {
    stop();
    pending = button;
    const token = request;
    const {photos,before,after,caption,guide:href} = button.dataset;
    const manual = button.hasAttribute('data-mf');
    const metering = button.hasAttribute('data-metering');
    status.hidden = true;
    let pair;
    try {
      if (manual) {
        await Promise.all([...focus.querySelectorAll('img')].map(img => {
          img.loading = 'eager';
          return img.decode();
        }));
      } else {
        const sources = photos.includes('|') ? photos.split('|') :
          ['before','after'].map(side => 'reference/camera/' + photos + '-' + side + '-small.jpg');
        pair = await Promise.all([loadPhoto(sources[1],after),loadPhoto(sources[0],before)]);
      }
    } catch {
      if (token === request) {
        status.hidden = false;
        pending = null;
      }
      return;
    }
    if (token !== request) return;
    pending = null;
    // Keep the previous pair intact until both replacements can be painted.
    frame.querySelector('.outgoing')?.remove();
    const wipe = !manual && !metering;
    const fadeWipe = wipe && !range.hidden && !reduced.matches && current !== button;
    focus.remove();
    const previous = document.createElement('div');
    previous.className = 'outgoing';
    previous.setAttribute('aria-hidden','true');
    previous.append(...frame.querySelectorAll(':scope > img'));
    if (manual) frame.prepend(focus);
    else frame.prepend(...pair);
    if (fadeWipe) {
      pair[1].after(previous);
      const fade = previous.animate({opacity:[1,0]},{duration:300,easing:motionCurve,fill:'forwards'});
      fade.onfinish = () => previous.remove();
    }
    if (current !== overview) current.setAttribute('aria-pressed','false');
    current = button;
    if (current !== overview) current.setAttribute('aria-pressed','true');
    const labels = manual ? focusLabels : [before,after];
    settings.forEach((button,i) => button.textContent = labels[i]);
    preview.querySelector('.cap-head span').textContent = button === overview ? 'Overview' :
      [rows.indexOf(button)+1,rows.length].map(n => String(n).padStart(2,'0')).join(' / ');
    guide.href = href;
    guide.querySelector('span').textContent = caption;
    meter.hidden = !metering;
    range.hidden = frame.querySelector('.divider').hidden = !wipe;
    preview.toggleAttribute('data-mf',manual);
    preview.toggleAttribute('data-optics',button.hasAttribute('data-crop'));
    if (button.dataset.crop) {
      crop.textContent = button.dataset.crop;
      exposure.textContent = button.dataset.exposure || '1/4000 s · ISO 1600';
    }
    preview.toggleAttribute('data-posing',button.hasAttribute('data-posing'));
    preview.toggleAttribute('data-composition',button.hasAttribute('data-composition'));
    if (metering) {
      setMeter(false);
      return;
    }
    delete preview.dataset.meter;
    if (manual) {
      setFocus(focusIndex);
      return;
    }
    range.setAttribute('aria-label',before + ' on the left, ' + after + ' on the right');

    const end = Number(button.dataset.split);
    const reveal = () => glideDivider(range,end,split,860);
    if (reduced.matches) split(end);
    else if (range.valueAsNumber >= 78) reveal();
    else glideDivider(range,88,split,470,reveal);
  }

  for (const button of rows) {
    const row = button.closest('tr');
    // Scrolling a row under a stationary pointer must not change the example.
    row.onpointermove = e => {
      if (e.pointerType !== 'mouse' || hover || !(e.movementX || e.movementY)) return;
      hover = setTimeout(() => {
        pauseTour();
        if (button !== (pending || current)) show(button);
      },150);
    };
    row.onpointerleave = () => {
      clearTimeout(hover);
      hover = null;
    };
    row.onclick = () => { pauseTour(); if (pending !== button) show(button); };
    button.onfocus = () => {
      if (button.matches(':focus-visible')) { pauseTour(); if (pending !== button) show(button); }
    };
  }
  overview.addEventListener('click', event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    pauseTour();
    // stopOutside cancels in-flight previews on navigation. Start after that reset.
    if (location.hash === overview.hash) show(overview);
    else window.addEventListener('hashchange', () => {
      if (location.hash === overview.hash) show(overview);
    }, {once:true});
  });
  preview.addEventListener('pointerenter',pauseTour);
  preview.addEventListener('pointerdown',takeControl);
  preview.addEventListener('focusin',takeControl);
  range.oninput = () => { takeControl(); split(range.valueAsNumber); };
  settings.forEach((button,i) => button.onclick = () => {
    if (focus.isConnected) setFocus(i);
    else if (!meter.hidden) setMeter(i===1);
    else glideDivider(range,i ? 0 : 100,split);
  });
  stopOutside(preview,stop);
  reduced.addEventListener('change',stop);
  new IntersectionObserver(([entry],observer) => {
    if (!entry.isIntersecting || entry.intersectionRatio < .6) return;
    observer.disconnect();
    if (interacted) return;
    const example = new URLSearchParams(location.search).get('comparison');
    if (example === 'optics') {
      show(overview);
      return;
    }
    if (['metering','mf','composition','posing','lens','sensor','isp'].includes(example)) {
      show(rows.find(button => button.hasAttribute('data-' + example)));
      return;
    }
    if (reduced.matches) return;
    const sequence = rows.filter(row => row.dataset.tour)
      .sort((a,b) => a.dataset.tour - b.dataset.tour);
    async function next() {
      const loading = show(sequence.shift());
      const token = request;
      await loading;
      if (token === request && !interacted && sequence.length) tour = setTimeout(next,3200);
    }
    next();
  },{threshold:.6}).observe(preview);
}
initCapabilityMatrix();
