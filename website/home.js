// Recorded observations from the Python example in #session.
async function initReplay() {
  const steps = [
    ['Observe','env.reset()', 'Start with the empty piano corner.'],
    ['Stage','set_pose · 25°','Place XBot and turn the subject 25°.'],
    ['Frame','zoom · 52 mm + look_at','At 1/4 s, the shutter is slower than the planner’s 1/60 s limit.'],
    ['Light','set_light · key','The key light brings the meter from −1.94 to −0.26 EV.'],
    ['Capture','shoot()', 'Final photograph · portrait.jpg']
  ];
  const log = one('#actions-log');
  const control = one('#run-loop');
  const caption = one('#loop-caption');
  const panel = one('.loop-view');
  let photo = panel.querySelector('img');
  let timer, index = 0, version = 0, playing = false;
  function pause() {
    playing = false;
    clearTimeout(timer);
    control.textContent = 'Play';
    control.setAttribute('aria-pressed','false');
  }
  stopOutside(panel,pause);
  control.disabled = true;
  const data = await fetch('assets/replay/camera.json').then(r => r.json());
  const buttons = steps.map(([title,call],i) => {
    const button = document.createElement('button');
    button.innerHTML = '<span>0'+(i+1)+'</span><b>'+title+'</b><code>'+call+'</code>';
    button.onclick = () => { pause(); show(i); };
    log.append(button);
    return button;
  });
  async function show(i) {
    const request = ++version;
    const next = new Image(1080,675);
    next.src = 'assets/replay/'+i+'.jpg';
    next.alt = steps[i][2];
    try {
      await next.decode();
    } catch {
      if (version === request) {
        pause();
        caption.textContent = 'Select a step to retry.';
      }
      return;
    }
    if (version !== request) return;
    index = i;
    photo.replaceWith(next);
    photo = next;
    const m = data[i];
    const meter = m.meter.toFixed(2).replace('-','−')+' EV';
    const settings = ['A','1/'+Math.round(1/m.shutter)+' s','f/'+m.aperture,'ISO '+m.iso,m.mm+' mm',meter];
    const status = one('.loop-data');
    status.replaceChildren(...settings.map(text => {
      const item = document.createElement('span');
      item.textContent = text;
      return item;
    }));
    status.hidden = i === steps.length-1;
    caption.textContent = steps[i][2];
    buttons.forEach((b,j) => {
      b.classList.toggle('done',j<i);
      b.setAttribute('aria-pressed',String(i===j));
    });
    if (!reduced.matches) {
      const signal = one('.loop-route i');
      signal.getAnimations().forEach(a => a.cancel());
      signal.animate([{backgroundPosition:'100% 0'},{backgroundPosition:'0% 0'}],{duration:420,easing:motionCurve});
      if (i < steps.length-1) {
        signal.animate([{backgroundPosition:'0 0'},{backgroundPosition:'100% 0'}],{delay:470,duration:420,easing:motionCurve});
      }
      next.animate([{opacity:.72},{opacity:1}],{duration:300,easing:settleCurve});
    }
    if (i === steps.length-1) pause();
    else if (playing) timer = setTimeout(() => show(i+1),2350);
  }
  control.disabled = false;
  control.onclick = () => {
    if (playing) return pause();
    playing = true;
    control.textContent = 'Pause';
    control.setAttribute('aria-pressed','true');
    show((index+1)%steps.length);
  };
  const visible = new IntersectionObserver(([entry]) => {
    if (!entry.isIntersecting) return;
    visible.disconnect();
    if (!version) show(0);
  });
  visible.observe(panel);
}
initReplay().catch(() => { one('#loop-caption').textContent = 'Recording unavailable.'; });

// Use the panorama catalog's projected cube faces and viewpoint bearings.
// Keep the full-resolution progressive viewer on the Scene page.
function initSceneStrip() {
  const keys = ['record_shop','hong_kong','japanese','amusement_park',
    'american_classroom','boutique','bakery','stairs'];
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
      if (!catalog) catalog = await fetch('panoramas/index.json').then(r=>r.json());
      if (token!==requested) return;
      const views = catalog[selected].conditions[time];
      const start = views[view];
      const path = 'panoramas/'+selected+'/'+time+'/'+view+'/';
      loader?.abort();
      loader = new AbortController();
      const n = stage.clientWidth>620 && !navigator.connection?.saveData ? 2:1;
      const next = await window.previewPanorama(path,start,n,loader.signal);
      if (token!==requested) return;
      if (!keep || !current) { yaw=start.yaw; pitch=start.pitch; }
      current=start;
      render=next;
      one('#view-name').textContent = scenes[selected];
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
    card.innerHTML='<span class="scene-thumb"><img loading="lazy" alt=""></span><span class="scene-caption">'+scenes[key]+'</span>';
    card.setAttribute('aria-pressed',String(key===selected));
    card.onclick=()=>select(key);
    strip.append(card);
    return card;
  });
  function updateThumbnails() {
    cards.forEach((card,i)=>card.querySelector('img').src='scenes/'+keys[i]+'-'+time+'.jpg');
  }
  buttonPair('.contact-head button',i=>{
    time=i?'night':'day';
    updateThumbnails();
    select(selected,view,true);
  });
  updateThumbnails();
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


// Both sides of the wipe are PhysBooth renders. The table compares documentation.
function initCapabilityMatrix() {
  const rows = all('#comparison [scope=row] button');
  const preview = one('.cap-preview');
  const frame = preview.querySelector('.comparison');
  const range = frame.querySelector('input');
  const settings = all('.cap-settings button');
  const guide = preview.querySelector('a');
  let current = rows.find(button => button.getAttribute('aria-pressed') === 'true');
  const status = preview.querySelector('[role=status]');
  let tour, hover, pending, request = 0, interacted = false;

  function split(value) {
    range.value = value;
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
    image.src = 'assets/' + source;
    try {
      await image.decode();
    } catch (error) {
      if (!source.endsWith('-small.jpg')) throw error;
      image.src = 'assets/' + source.replace('-small.jpg','.jpg');
      await image.decode();
    }
    return image;
  }

  async function show(button) {
    stop();
    pending = button;
    const token = request;
    const {photos,before,after,caption,guide:href} = button.dataset;
    const sources = photos.includes('|') ? photos.split('|') :
      ['before','after'].map(side => 'reference/camera/' + photos + '-' + side + '-small.jpg');
    status.hidden = true;
    let pair;
    try {
      pair = await Promise.all([loadPhoto(sources[1],after),loadPhoto(sources[0],before)]);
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
    const previous = document.createElement('div');
    previous.className = 'outgoing';
    previous.setAttribute('aria-hidden','true');
    previous.append(...frame.querySelectorAll('img'));
    frame.prepend(...pair);
    if (!reduced.matches && current !== button) {
      pair[1].after(previous);
      const fade = previous.animate({opacity:[1,0]},{duration:300,easing:motionCurve,fill:'forwards'});
      fade.onfinish = () => previous.remove();
    }
    current.setAttribute('aria-pressed','false');
    current = button;
    current.setAttribute('aria-pressed','true');
    settings[0].textContent = before;
    settings[1].textContent = after;
    preview.querySelector('.cap-head span').textContent = [rows.indexOf(button)+1,rows.length].map(n => String(n).padStart(2,'0')).join(' / ');
    guide.href = href;
    guide.querySelector('span').textContent = caption;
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
  preview.addEventListener('pointerenter',pauseTour);
  preview.addEventListener('pointerdown',takeControl);
  preview.addEventListener('focusin',takeControl);
  range.oninput = () => { takeControl(); split(range.valueAsNumber); };
  settings.forEach((button,i) => button.onclick = () => glideDivider(range,i ? 0 : 100,split));
  stopOutside(preview,stop);
  reduced.addEventListener('change',stop);
  new IntersectionObserver(([entry],observer) => {
    if (!entry.isIntersecting || entry.intersectionRatio < .6) return;
    observer.disconnect();
    if (interacted || reduced.matches) return;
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
