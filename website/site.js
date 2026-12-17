const one = selector => document.querySelector(selector);
const all = selector => [...document.querySelectorAll(selector)];
const menu = one('#menu');
function toggleMenu(open) {
  menu.setAttribute('aria-expanded', String(open));
  one('nav').classList.toggle('open', open);
}
menu.addEventListener('click', () => toggleMenu(!one('nav').classList.contains('open')));
one('header').addEventListener('click', event => {
  if (event.target.closest('a')) toggleMenu(false);
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && one('nav').classList.contains('open')) {
    toggleMenu(false);
    menu.focus();
  }
});

const chapters = all('.chapters section');
const contents = all('.contents a');
const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
// Keep the native keyboard step at 1%, but draw at subpixel precision.
const rootStyle = getComputedStyle(document.documentElement);
const motionCurve = rootStyle.getPropertyValue('--ease-move').trim();
const settleCurve = rootStyle.getPropertyValue('--ease-settle').trim();
const slides = new WeakMap();
function stopSlide(range) {
  cancelAnimationFrame(slides.get(range));
  slides.delete(range);
}
function glideDivider(range, end, render, duration = 480, done) {
  stopSlide(range);
  const from = parseFloat(range.closest('.comparison')?.style.getPropertyValue('--split') || range.value);
  if (reduced.matches || from === end) return render(end);
  const start = performance.now();
  function tick(now) {
    const t = reduced.matches ? 1 : Math.max(0, Math.min(1, (now-start)/duration));
    // Quintic smoothstep starts and finishes with zero speed and acceleration.
    const eased = t*t*t*(10 + t*(6*t - 15));
    render(t === 1 ? end : from + (end-from)*eased);
    if (t < 1) slides.set(range,requestAnimationFrame(tick));
    else {
      slides.delete(range);
      done?.();
    }
  }
  slides.set(range,requestAnimationFrame(tick));
}

const blocks = all('[data-reveal]');
const home = one('#home');
const masthead = one('header');
let frame = 0;
function updateScroll() {
  frame = 0;
  if (home.hidden) return;
  const height = window.innerHeight;
  const top = masthead.offsetHeight;
  const marker = top + height * .25;
  let index = 0;
  chapters.forEach((chapter, i) => {
    if (chapter.getBoundingClientRect().top < marker) index = i;
  });
  if (window.scrollY + height >= document.documentElement.scrollHeight - 3) index = chapters.length - 1;
  contents.forEach((a,i) => {
    if (i === index) a.setAttribute('aria-current', 'location');
    else a.removeAttribute('aria-current');
  });
  if (reduced.matches) return;
  // Measure the unmoving wrappers. Transform their children so the scroll distance
  // stays independent of the animation, including when reversing direction.
  const fade = Math.min(170, height * .19);
  const progress = blocks.map(block => {
    const box = block.getBoundingClientRect();
    const enter = (height - box.top) / Math.min(fade, box.height * .65 + 32);
    const exit = (box.bottom - top) / Math.min(fade, box.height * .65 + 32);
    const hidden = 1 - Math.max(0, Math.min(enter, exit, 1));
    return enter < exit ? hidden : -hidden;
  });
  blocks.forEach((block, i) => {
    const ratio = progress[i];
    block.style.setProperty('--offset', (ratio * 52).toFixed(1)+'px');
    block.style.setProperty('--visibility', (1-Math.abs(ratio)).toFixed(3));
  });
}
function queueScroll() {
  if (!frame) frame = requestAnimationFrame(updateScroll);
}
window.addEventListener('scroll', queueScroll, {passive:true});
window.addEventListener('resize', queueScroll);
reduced.addEventListener('change', queueScroll);
document.fonts.ready.then(queueScroll);
function route() {
  const pages = all('main > section');
  const target = location.hash === '#optical-bench' ? one('#optical-bench')
    : chapters.find(p => p.id === location.hash.slice(1));
  const [pageId, anchor, time] = location.hash.slice(1).split('/');
  const routeId = pageId === 'doc' ? 'guides' : pageId;
  const current = pages.find(p => p.id === routeId) || home;
  const section = anchor && document.getElementById(pageId + '/' + anchor);
  pages.forEach(p => p.hidden = p !== current);
  for (const a of all('nav a')) {
    if (a.hash === '#' + (current.dataset.nav || current.id)) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  }
  document.title = current === home ? 'PhysBooth — Agentic Photography Simulator'
    : current.querySelector('h1').textContent + ' — PhysBooth';
  document.documentElement.classList.remove('start-tour');
  window.sceneTour(current.id === 'scene', anchor, time);
  if (current.id === 'gallery') showScene();
  if (section && current.contains(section)) {
    if (section.matches('details.try-code')) section.open = true;
    section.scrollIntoView({behavior:'instant'});
  }
  else if (target) target.scrollIntoView();
  else window.scrollTo({top:0, behavior:"instant"});
  queueScroll();
}

let selectedMask = 15;
// The example can show a subset of the actions allowed by the selected task.
let shownMask = 15;
let playTimer;
const playShot = one('#play-shot');
const shotSteps = all('.shot-steps [data-bit]');
const controls = all('.toggles [role="switch"]');
let variant = one('#variant');
const variantLabel = one('#variant-label');
const descriptions = ['Sit and play', '47 mm', 'Key light', '+1 EV'];
const plates = new Map([[15, variant]]);

// Keep the image nodes so switching back never depends on HTTP cache policy.
function plate(mask) {
  if (!plates.has(mask)) {
    const img = new Image(720, 540);
    img.fetchPriority = mask === selectedMask ? 'high' : 'low';
    img.src = 'assets/record/' + mask + (mask & 1 ? '.jpg' : '.jpg?v=stand');
    plates.set(mask, img);
  }
  return plates.get(mask);
}

const scrub = one('#scrub');
const original = one('#original');
const shotFrame = one('.shot-frame');
const readout = all('.shot-readout span');
let comparing = false;
let revision = 0;
let motionFrames, moveIndex = 0;
// The 25 intermediate views were rendered with an eased camera path in Cycles.
// They only apply to the seated, ambient-light sequence, before exposure changes.
function prepareMove() {
  if (motionFrames || reduced.matches || navigator.connection?.saveData) return;
  motionFrames = Array.from({length:25}, (_, i) => {
    const img = new Image(840,630);
    img.src = 'assets/move/' + String(i).padStart(2,'0') + '.jpg';
    img.alt = 'Moving from the wide view to the piano keys';
    return img;
  });
}
function playMove() {
  if (!motionFrames?.every(img => img.naturalWidth) || reduced.matches) return showPlate(3);
  scrub.classList.add('moving');
  variantLabel.textContent = 'Reframe';
  const tick = () => {
    const index = moveIndex;
    const u = index / 24;
    const eased = u*u*(3-2*u);
    const progress = (1+eased)/Number(scrub.max);
    scrub.style.setProperty('--percent',100*progress+'%');
    one('#changes').textContent = 'Move closer · 32 → 47 mm';
    const img = motionFrames[index];
    readout[1].textContent = Math.round(32 + 15*eased) + ' mm';
    img.className = 'travelling';
    shotFrame.querySelector('.travelling')?.remove();
    shotFrame.append(img);
    if (++moveIndex < motionFrames.length) playTimer = setTimeout(tick,48);
    else showPlate(3);
  };
  tick();
}
function stopShot() {
  clearTimeout(playTimer);
  playShot.setAttribute('aria-pressed', 'false');
  playShot.textContent = 'Play';
}
function enabledSteps() {
  return shotSteps.filter(button => !button.disabled);
}
function nextStep() {
  return enabledSteps().find(button => Number(button.dataset.bit) & ~shownMask);
}
function showStep(bit) {
  showPlate(selectedMask & (bit ? bit * 2 - 1 : 0));
}
function seek(bit) {
  stopShot();
  showStep(bit);
}
shotSteps.forEach(button => button.onclick = () => seek(Number(button.dataset.bit)));
scrub.oninput = () => seek(Number(enabledSteps()[scrub.value].dataset.bit));
original.onclick = () => {
  stopShot();
  showPlate(shownMask, !comparing);
};
playShot.onclick = () => {
  if (playShot.getAttribute('aria-pressed') === 'true') return stopShot();
  if ((selectedMask & 3) === 3) prepareMove();
  playShot.setAttribute('aria-pressed','true');
  playShot.textContent = 'Pause';
  const next = nextStep();
  if (!next || comparing) showPlate(0);
  else if (shownMask === 1 && selectedMask & 2) playMove();
  else showStep(Number(next.dataset.bit));
};
function stopOutside(element, stop) {
  window.addEventListener('hashchange', stop);
  document.addEventListener('visibilitychange', () => { if (document.hidden) stop(); });
  new IntersectionObserver(([entry]) => { if (!entry.isIntersecting) stop(); }).observe(element);
}
stopOutside(shotFrame, stopShot);

function showPlate(mask, compare = false) {
  moveIndex = 0;
  shownMask = mask;
  comparing = compare;
  const token = ++revision;
  const visible = compare ? 0 : mask;
  const img = plate(visible);
  original.setAttribute('aria-pressed', String(compare));
  original.textContent = compare ? 'Return to shot' : 'Initial view';
  original.hidden = !mask;
  const steps = enabledSteps();
  const activeStep = steps.findLast(b => Number(b.dataset.bit) & mask) || steps[0];
  const idx = steps.indexOf(activeStep);
  scrub.classList.remove('moving');
  scrub.disabled = !selectedMask;
  scrub.max = Math.max(1,steps.length - 1);
  scrub.value = idx;
  scrub.setAttribute('aria-valuetext', activeStep.textContent);
  scrub.style.setProperty('--percent', 100*idx/scrub.max + '%');
  shotSteps.forEach(b => {
    b.hidden = b.disabled;
    b.setAttribute('aria-pressed', String(b === activeStep));
  });

  function show() {
    if (token !== revision) return;
    shotFrame.removeAttribute('aria-busy');
    shotFrame.querySelector('.travelling')?.remove();
    if (!img.naturalWidth) {
      stopShot();
      plates.delete(visible);
      variantLabel.textContent = 'Image unavailable';
      one('#changes').textContent = 'Select the step again to retry.';
      return;
    }
    if (variant !== img) {
      variant.removeAttribute('id');
      img.id = 'variant';
      variant.replaceWith(img);
      variant = img;
    }
    const changes = descriptions.filter((_,i) => visible & (1 << i));
    img.alt = (visible & 1 ? 'XBot playing the piano. ' : 'XBot standing beside the bench. ') + changes.join(', ');
    const values = ['f/3.2',visible & 2 ? '47 mm':'32 mm',visible & 4 ? 'Key on':'Key off',visible & 8 ? '+1 EV':'0 EV'];
    readout.forEach((el,i) => {
      if (el.textContent === values[i]) return;
      el.textContent = values[i];
      if (!reduced.matches) el.animate([{color:'#dff45b'}, {color:'#dff45b',offset:.55},{color:'#fff'}],{duration:900,easing:motionCurve});
    });
    const next = nextStep();
    shotFrame.classList.toggle('finished', !next && !compare && mask !== 0);
    variantLabel.textContent = compare || !mask ? 'Initial view' : next ? activeStep.textContent : 'Final frame';
    one('#changes').textContent = changes.length ? changes.join(' · ') : 'Standing · 32 mm · Ambient light';
    if (playShot.getAttribute('aria-pressed') === 'true') {
      if (!next) stopShot();
      else playTimer = setTimeout(() => {
        if (mask === 1 && selectedMask & 2) playMove();
        else showStep(Number(next.dataset.bit));
      },1650);
    }
  }
  if (img.complete) return show();
  shotFrame.setAttribute('aria-busy','true');
  variantLabel.textContent = 'Loading…';
  img.fetchPriority = 'high';
  img.onload = img.onerror = () => {
    img.onload = img.onerror = null;
    show();
  };
}

// Only fetch views one click away. Leave bandwidth for a user's next choice.
function warmChoices() {
  if (navigator.connection?.saveData) return;
  controls.forEach((_, i) => plate(selectedMask ^ (1 << i)));
}
if ('IntersectionObserver' in window) {
  const nearby = new IntersectionObserver(entries => {
    if (!entries.some(entry => entry.isIntersecting)) return;
    nearby.disconnect();
    warmChoices();
  }, {rootMargin: '360px'});
  nearby.observe(one('.workbench'));
}

// The masks describe illustrative plates. A named task uses the SDK preset,
// including automatic controls and any capabilities beyond the four switches.
const studies = [
  [15, 'Joint planning', 'joint', 'Coordinate the subject, camera and lighting. Seat the pianist, frame both hands and bring out the sheet music.'],
  [2, 'Viewfinder planning', 'composition_only', 'Find a closer view by adjusting camera position, angle and focal length.'],
  [1, 'Subject staging', 'staging_only', 'Seat the subject at the piano with both hands on the keys. Keep the original framing.'],
  [3, 'Pose + camera', null, 'Place the subject at the piano and find a view that shows the fingers and keys. Leave the lighting and exposure fixed.'],
  [4, 'Lighting', 'lighting_only', 'Use a portable light to separate the subject from the room. Keep the camera settings fixed.'],
  [8, 'Exposure', 'exposure_only', 'Bring out shadow detail with the camera controls, keeping the scene lighting fixed.'],
  [12, 'Lighting + exposure', 'lighting_exposure', 'Balance the key light with the existing lamp, then choose an exposure for the room.']
];
const studyMenu = one('#studies');
for (const [mask,name] of studies) studyMenu.add(new Option(name,mask));
const custom = new Option('Custom task','custom');
custom.disabled = true;
studyMenu.add(custom);
studyMenu.onchange = () => setControls(Number(studyMenu.value));
one('#joint-link').onclick = () => setControls(15);

function setControls(mask, initial = false) {
  // Plate number = staging + 2 × framing + 4 × key light + 8 × exposure.
  selectedMask = mask;
  stopShot();
  playShot.disabled = !mask;
  shotSteps.forEach(button => {
    const bit = Number(button.dataset.bit);
    button.disabled = bit !== 0 && !(mask & bit);
  });
  const fields = [];
  controls.forEach((button, i) => {
    const on = Boolean(mask & (1 << i));
    button.setAttribute('aria-checked', String(on));
    if (on) {
      const field = button.dataset.field;
      if (field === 'camera') fields.push('camera.position', 'camera.orientation', 'camera.focal_length');
      else fields.push(field);
    }
  });
  showPlate(mask);
  if (!initial) warmChoices();
  const study = studies.find(row => row[0] === mask);
  custom.textContent = mask ? 'Custom task' : 'Fixed controls';
  studyMenu.value = study ? String(mask) : 'custom';
  one('#brief').textContent = study ? study[3] : mask
    ? 'Your planner can use the selected controls.'
    : 'Choose a task or enable individual controls.';
  const preset = study?.[2];
  const args = fields.map(key => '    "' + key + '",').join('\n');
  const task = preset ? '"' + preset + '"' : 'Task(controllable=[' + (args ? '\n' + args + '\n' : '') + '])';
  one('#permissions').textContent = `from physbooth import PhysBooth${preset ? '' : ', Task'}

task = ${task}
with PhysBooth(
    "record_shop", actor="XBot",
    initial_placement="standing",
    initial_viewport="piano_corner",
    task=task,
) as env:
    env.reset()
    print(env.planner.available_actions())`;
  queueScroll();
}
controls.forEach((button,i) => button.onclick = () => {
  setControls(selectedMask ^ (1 << i));
});
one('#reset-controls').onclick = () => setControls(0);
one('#enable-controls').onclick = () => setControls(15);
setControls(15, true);
// Play once on first arrival. A deliberate choice always takes priority.
if (!reduced.matches && !navigator.connection?.saveData) {
  const arrival = new IntersectionObserver(([entry]) => {
    if (entry.intersectionRatio < .62) return;
    arrival.disconnect();
    if (!document.hidden && !reduced.matches && revision === 1) playShot.click();
  },{threshold:.62});
  arrival.observe(shotFrame);
}
one('.settings').addEventListener('toggle',queueScroll);
function buttonPair(selector, handler) {
  const buttons = all(selector);
  buttons.forEach((button,i) => button.onclick = () => {
    buttons.forEach(b => b.setAttribute('aria-pressed',String(b === button)));
    handler(i);
  });
}
// Clip the left capture without moving or resizing either image.
const detail = one('#camera-detail');
const detailFigure = detail.querySelector('figure');
detail.querySelector('button').onclick = () => detail.close();
detail.addEventListener('click', event => {
  if (event.target === detail) detail.close();
});
detail.addEventListener('close', () => detailFigure.replaceChildren());

function setStudySplit(study, value) {
  study.querySelector('input').value = value;
  study.querySelector('.comparison').style.setProperty('--split',value+'%');
  study.dispatchEvent(new Event('split'));
}

for (const study of all('.camera-studies figure')) {
  const frame = study.querySelector('.comparison');
  const slider = frame.querySelector('input');
  const updateSplit = () => {
    stopSlide(slider);
    setStudySplit(study,slider.valueAsNumber);
  };
  slider.addEventListener('pointerdown',() => stopSlide(slider));
  slider.addEventListener('input', updateSplit);
  updateSplit();

  frame.querySelector('.enlarge').onclick = () => {
    stopSlide(slider);
    const larger = frame.cloneNode(true);
    larger.querySelector('.enlarge').remove();
    for (const image of larger.querySelectorAll('img')) image.sizes = 'auto, 90vw';
    const labels = study.querySelector('.values').cloneNode(true);
    for (const label of labels.querySelectorAll('[data-full]')) label.textContent = label.dataset.full;
    const handle = larger.querySelector('input');
    handle.value = slider.value;
    handle.oninput = () => {
      slider.value = handle.value;
      larger.style.setProperty('--split', handle.value + '%');
      updateSplit();
    };
    one('#detail-title').textContent = study.querySelector('h3').textContent;
    detailFigure.replaceChildren(larger, labels);
    detail.showModal();
  };
}

// Projected probe locations in the 840 x 630 reference frame. Values come
// from the same geometry and lamp positions as the pre-rendered stills.
const samples = [
  ['Shoulder',408,225], ['Sheet music',529,239], ['Rug',554,536],
  ['Back wall',705,208], ['Cabinet',91,393]
];
const labFrame = one('#probe-photo');
const probes = one('#probes');
const angle = one('#azimuth'), radius = one('#radius');
const map = one('#light-map');
const beam = one('#beam');
const keyButtons = all('.lab-inputs div:first-child button');
let labPhoto = one('#probe-photo img');
let keyOn = true, extraStop = true, chosen = 0;
let measurements, currentProbe, labRequest = 0;
const pins = [], meters = [];
samples.forEach(([label,x,y],i) => {
  const pin = document.createElement('button');
  pin.style.left = x/840*100 + '%';
  pin.style.top = y/630*100 + '%';
  pin.textContent = i+1;
  pin.setAttribute('aria-label',label);
  const meter = document.createElement('button');
  meter.innerHTML = '<span><b>'+(i+1)+'</b>'+label+'</span><i></i><output></output>';
  pin.onclick = meter.onclick = () => { chosen = i; showReadings(); };
  pins.push(pin);
  meters.push(meter);
  labFrame.append(pin);
  probes.append(meter);
});
function showReadings() {
  if (!measurements || !currentProbe) return;
  const max = Math.ceil(Math.max(...Object.values(measurements).flat())/100)*100;
  one('#lux-scale').textContent = '0 – '+max+' lx';
  const readings = measurements[currentProbe];
  meters.forEach((meter,i) => {
    for (const item of [meter,pins[i]]) item.setAttribute('aria-pressed',String(chosen===i));
    meter.style.setProperty('--value',readings[i]/max*100+'%');
    const lux = Math.round(readings[i])+' lx';
    meter.querySelector('output').value = lux;
    pins[i].dataset.lux = lux;
    pins[i].setAttribute('aria-label',samples[i][0]+' · '+lux);
  });
  const change = Math.round(readings[chosen])-Math.round(measurements.off[chosen]);
  one('#reading').textContent = samples[chosen][0]+' · '+(change>0?'+':'')+change+' lx from the key. Changing exposure leaves this reading unchanged.';
}
function updatePlan() {
  const a = angle.valueAsNumber*Math.PI/180;
  const r = radius.valueAsNumber*.517;
  const x = 150+r*Math.sin(a), y = 18+r*Math.cos(a);
  const dx = Math.cos(a)*24, dy = Math.sin(a)*24;
  beam.children[0].setAttribute('d', 'M'+x+' '+y+'L'+(150-dx)+' '+(18+dy)+' L'+(150+dx)+' '+(18-dy)+'Z');
  beam.children[1].setAttribute('d','M150 18L'+x+' '+y);
  for (const dot of beam.querySelectorAll('circle')) {
    dot.setAttribute('cx',x);
    dot.setAttribute('cy',y);
  }
  beam.style.opacity = keyOn ? 1 : .28;
  angle.nextElementSibling.value = angle.value+'°';
  radius.nextElementSibling.value = (radius.value/100).toFixed(2)+' m';
  radius.setAttribute('aria-valuetext',radius.nextElementSibling.value);
  angle.setAttribute('aria-valuetext',angle.nextElementSibling.value);
  keyButtons.forEach((b,i)=>b.setAttribute('aria-pressed',String(Boolean(i)===keyOn)));
}
async function updateLab() {
  updatePlan();
  const request = ++labRequest;
  const sample = keyOn ? angle.value+'_'+radius.value : 'off';
  const url = 'assets/orbit/'+sample+'_'+Number(extraStop)+'.jpg';
  const next = new Image(840,630);
  next.src = url;
  next.alt = 'XBot at the piano, key light '+(keyOn ? angle.value+'°, radius '+radius.value/100+' m' : 'off')+(extraStop?', +1 EV':', 0 EV');
  try {
    await next.decode();
    if (request !== labRequest) return;
    labPhoto.replaceWith(next);
    labPhoto = next;
    currentProbe = sample;
    showReadings();
  } catch {
    if (request !== labRequest) return;
    labPhoto.hidden = true;
    currentProbe = null;
    one('#reading').textContent = 'Image unavailable. Select another position.';
  }
}
function relight() { keyOn = true; updateLab(); }
angle.oninput = radius.oninput = relight;
function dragLight(e) {
  if (!map.hasPointerCapture(e.pointerId)) return;
  const pt = new DOMPoint(e.clientX,e.clientY).matrixTransform(map.getScreenCTM().inverse());
  const dx = pt.x-150, dy = pt.y-18;
  const last = angle.value+':'+radius.value;
  angle.value = Math.atan2(dx,dy)*180/Math.PI;
  radius.value = Math.hypot(dx,dy)/.517;
  if (!keyOn || last!==angle.value+':'+radius.value) relight();
}
map.onpointerdown = e => { if (!e.button) { map.setPointerCapture(e.pointerId); dragLight(e); } };
map.onpointermove = dragLight;
buttonPair('.lab-inputs div:first-child button', i => { keyOn=!!i; updateLab(); });
buttonPair('.lab-inputs div:last-child button', i => { extraStop=!!i; updateLab(); });
updatePlan();
currentProbe = '15_145';
fetch('assets/orbit/lux.json').then(r=>r.json()).then(data => {
  measurements = data;
  showReadings();
}).catch(()=>{ one('#reading').textContent='Surface readings unavailable.'; });

const tasks = {
  joint: 'Combine posing, camera control and lighting. The available actions depend on the actor and the equipment you select.',
  staging_only: 'Adjust subject placement, pose, hands and gaze. The camera handles focus and shutter speed.',
  pose_only: 'Change body and hand articulation while keeping the subject’s root position and orientation fixed.',
  composition_only: 'Move the camera, change its angle and adjust focal length. Focus and shutter speed are automatic.',
  viewpoint_only: 'Explore camera positions and angles at a fixed focal length.',
  exposure_only: 'Choose exposure mode, aperture, shutter speed, ISO and metering. Equipped ND and diffusion filters are available too.',
  camera_only: 'Adjust framing, focus, exposure, white balance and camera motion during the shot.',
  lighting_only: 'Arrange off-camera lights, reflectors and flags with exposure and focus held fixed.',
  lighting_exposure: 'Combine portable lights, flash, exposure, white balance and deliberate camera motion.',
  available_light: 'Pose the subject and adjust framing, exposure and white balance under existing light. Portable lights and flash must be off.'
};
for (const [id, description] of Object.entries(tasks)) {
  const button = document.createElement('button');
  button.textContent = id;
  one('#choices').append(button);
  button.onclick = () => {
    all('#choices button').forEach(b => b.setAttribute('aria-pressed', String(b === button)));
    one('#task-title').textContent = id.replaceAll('_', ' ').replace(/^./, x => x.toUpperCase());
    one('#task-info').textContent = description;
    one('#task-reference').href = '#ref-task/' + id;
    one('#task-code').textContent = `from physbooth import PhysBooth

with PhysBooth(
    actor="XBot", initial_placement="standing",
    task="${id}",
) as env:
    env.reset()
    print(env.planner.available_actions())`;
  };
}
one('#choices button').click();

const scenes = {
  american_classroom: 'American Classroom', amusement_park: 'Amusement Park',
  bakery: 'Bakery', boutique: 'Boutique', hong_kong: 'Hong Kong',
  japanese: 'Japanese', record_shop: 'Record Shop', stairs: 'Stairs'
};
const selector = one('#location');
for (const [key, title] of Object.entries(scenes)) selector.add(new Option(title, key));
const switches = all('.gallery-controls button');
function showScene() {
  const scene = selector.value;
  const lighting = switches[0].getAttribute('aria-pressed') === 'true' ? 'day' : 'night';
  const frame = scene + '-' + lighting;
  one('#capture').src = './scenes/' + frame + '.jpg';
  one('#capture').alt = scenes[scene] + ' by ' + lighting;
  one('#gallery figcaption').textContent = readings[frame];
  one('#scene-code').textContent = `from physbooth import PhysBooth

with PhysBooth(
    "${scene}",
    actor=None,
    initial_viewport="default",
    lighting_condition="${lighting}",
    camera="full_frame",
    handheld_blur=False,
) as env:
    view = env.reset()
    view.image.save("scene.jpg")`;
}
selector.onchange = showScene;
switches.forEach(button => button.onclick = () => {
  switches.forEach(b => b.setAttribute('aria-pressed', String(b === button)));
  showScene();
});

buttonPair('.camera-studies .segments button', index => {
  all('.camera-studies figure').forEach((figure,i) => figure.hidden = i !== index);
  queueScroll();
});
buttonPair('.sdk-output button', index => {
  all('.sdk-output img').forEach((image,i) => image.hidden = i !== index);
  one('.sdk-output figcaption').textContent = index ? 'portrait.jpg' : 'Observation · 52 mm';
});

// Follow the pressed button, including presets selected by the individual switches.
for (const bar of all('.segments')) {
  function placeSelection(reveal) {
    const selected = bar.querySelector('[aria-pressed=true]');
    if (!selected || !bar.clientWidth) {
      bar.classList.remove('ready');
      bar.style.removeProperty('--selection-width');
      return;
    }
    const left = selected.offsetLeft;
    const width = selected.offsetWidth;
    bar.style.setProperty('--selection-left', left + 'px');
    bar.style.setProperty('--selection-width', width + 'px');
    if (left < bar.scrollLeft || left + width > bar.scrollLeft + bar.clientWidth) {
      bar.scrollTo({left:left + (width - bar.clientWidth) / 2, behavior:reveal && !reduced.matches ? 'smooth' : 'instant'});
    }
    bar.classList.add('ready');
  }
  new MutationObserver(() => placeSelection(true)).observe(bar, {
    subtree:true, attributes:true, attributeFilter:['aria-pressed']
  });
  const size = new ResizeObserver(() => placeSelection(false));
  size.observe(bar);
  bar.querySelectorAll('button').forEach(button => size.observe(button));
  placeSelection(false);
}



for (const block of all('pre')) {
  if (block.closest('.signature')) continue;
  const button = document.createElement('button');
  button.textContent = 'Copy';
  button.onclick = async () => {
    const code = block.querySelector('code');
    try {
      await navigator.clipboard.writeText(code.textContent);
      button.textContent = 'Copied';
    } catch {
      const selection = window.getSelection();
      selection.selectAllChildren(code);
      button.textContent = 'Selected';
    }
    setTimeout(() => button.textContent = 'Copy', 1500);
  };
  block.append(button);
}
window.addEventListener('hashchange', route);
route();

// Loop the exposure while the diagram is visible. The diagram illustrates the
// simulation stages. Only the two photographic plates are SDK outputs.
function setupCaptureFlow(demo) {
  const stages = demo.querySelectorAll('li');
  const motion = [];
  const duration = 9600;
  function animate(node, frames, delay, length, iterations = 1) {
    // Give every track the same end time so the loops stay in sync.
    const clip = node.animate(frames, {
      delay, duration:length, iterations, easing:'ease-in-out', fill:'backwards',
      endDelay:duration - delay - length * iterations
    });
    clip.pause();
    motion.push(clip);
  }
  const shift = (x,y) => 'translate(' + x + 'px,' + y + 'px)';
  const starts = [0,2050,4150,6400];
  stages.forEach((stage,i) => {
    animate(stage.querySelector('h3'), [
      {color:'var(--ink)'}, {color:'var(--lime)',offset:.14},
      {color:'var(--lime)',offset:.84}, {color:'var(--ink)'}
    ], starts[i], 2100);
    if (i === 3) return;
    stage.querySelector('.capture-stage').insertAdjacentHTML('beforeend',
      '<svg class="capture-link" aria-hidden="true" viewBox="0 0 36 60"><path d="M4 30H31M24 24L31 30 24 36" stroke="currentColor"/><circle cx="5" cy="30" r="3.5" opacity="0" fill="#ffad43"/></svg>');
    animate(stage.querySelector('.capture-link circle'), [
      {opacity:0, transform:shift(0,0)}, {opacity:1,offset:.35},
      {opacity:1,offset:.75}, {opacity:0, transform:shift(26,0)}
    ], starts[i+1]-410, 640);
  });

  // Follow parallel rays through the lens to the same focal point.
  demo.querySelectorAll('.rays use').forEach((dot,i) => {
    const x = dot.x.baseVal.value, y = dot.y.baseVal.value;
    animate(dot, [
      {transform:shift(6-x,0), opacity:0}, {opacity:1,offset:.1},
      {transform:shift(96-x,0),offset:.48}, {opacity:1,offset:.95},
      {transform:shift(194-x,84-y),opacity:0}
    ], [120,0,240,75,180][i], 850, 2);
  });
  animate(demo.querySelector('.focal-spot'), [{opacity:.24},{opacity:1},{opacity:.24}],710,850,2);
  // Each event pairs an arriving photon with a charge in the well below.
  // These illustrative timings are independent of the camera noise model.
  const arrivals = demo.querySelector('.arrivals');
  const source = arrivals.firstElementChild;
  for (const dot of arrivals.children) {
    animate(dot, [{opacity:0},{opacity:0}],0,duration);
  }
  demo.querySelectorAll('.electrons circle').forEach(charge => {
    const x = charge.cx.baseVal.value;
    const well = Math.floor(x / 30);
    const dot = source.cloneNode();
    dot.setAttribute('x', x + 38);
    dot.setAttribute('y', 78 + well * 3);
    dot.setAttribute('opacity', 0);
    arrivals.append(dot);
    const start = 1950 + Number(charge.dataset.delay);
    animate(dot, [
      {opacity:0,transform:shift(0,-71)}, {opacity:1,offset:.16},
      {opacity:1,offset:.9}, {opacity:0,transform:shift(0,0)}
    ], start, 620);
    animate(charge, [
      {opacity:0,transform:shift(0, -charge.cy.baseVal.value)},
      {opacity:1,offset:.35}, {opacity:1,transform:shift(0,0)}
    ], start+580, 320);
  });
  animate(demo.querySelector('.electrons'), [
    {opacity:1,offset:0},{opacity:1,offset:.95},{opacity:0}
  ],0,duration);

  // Bring the reconstructed red, green and blue planes into registration.
  demo.querySelectorAll('.rgb-plane').forEach((plane,i) => {
    const dx = 39*(1-i);
    animate(plane, [
      {transform:shift(0,0)},
      {transform:shift(dx,9*(i-1)),offset:.49,opacity:1},
      {transform:shift(dx,9*(i-1)),offset:.76,opacity:0},
      {transform:shift(0,0),opacity:1}
    ],4230,2170);
  });
  animate(demo.querySelector('.rgb-result'), [
    {opacity:0},{opacity:1,offset:.16},{opacity:1,offset:.72},{opacity:0}
  ],5220,1210);
  animate(demo.querySelector('.image-wipe'), [
    {transform:shift(-196,0)},{transform:shift(0,0)}
  ],6480,1750);
  animate(demo.querySelector('.scan-line'), [
    {opacity:0,transform:shift(0,0)}, {opacity:1,offset:.05},
    {opacity:1,offset:.95}, {opacity:0,transform:shift(196,0)}
  ],6480,1750);

  let visible = false, paused = false;
  const toggle = one('#pause-flow');
  toggle.onclick = () => {
    paused = !paused;
    toggle.textContent = paused ? 'Play animation' : 'Pause animation';
    toggle.setAttribute('aria-pressed',String(paused));
    sync();
  };
  function sync() {
    toggle.hidden = reduced.matches;
    for (const clip of motion) {
      if (reduced.matches) clip.cancel();
      else if (!paused && visible && !document.hidden) clip.play();
      else clip.pause();
    }
  }
  motion[0].onfinish = () => {
    for (const clip of motion) clip.currentTime = 0;
    sync();
  };
  reduced.addEventListener('change',sync);
  document.addEventListener('visibilitychange',sync);
  new IntersectionObserver(([entry]) => {
    visible = entry.intersectionRatio >= .45;
    sync();
  },{threshold:[.45]}).observe(demo);
  sync();
}
if (Element.prototype.animate && window.IntersectionObserver) setupCaptureFlow(one('.capture-demo'));
