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
  const target = chapters.find(p => p.id === location.hash.slice(1));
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

function showPlate(mask, changes) {
  const img = plate(mask);
  const frame = variant.parentElement;
  function show() {
    if (selectedMask !== mask) return;
    frame.removeAttribute('aria-busy');
    if (!img.naturalWidth) {
      plates.delete(mask);
      variantLabel.textContent = 'Image unavailable';
      one('#changes').textContent = 'Could not load the preview. Toggle a control to retry.';
      return;
    }
    if (variant !== img) {
      variant.removeAttribute('id');
      img.id = 'variant';
      variant.replaceWith(img);
      variant = img;
    }
    img.alt = (mask & 1 ? 'XBot playing the piano. ' : 'XBot standing on the rug beside the bench. ') + changes.join(', ');
    variantLabel.textContent = mask ? 'Example result' : 'No adjustments';
  }
  if (img.complete) return show();
  frame.setAttribute('aria-busy', 'true');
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
for (const [mask, name] of studies) {
  const button = document.createElement('button');
  button.textContent = name.replace(/ planning$/, '').replace('Subject staging', 'Staging');
  button.setAttribute('aria-label', name);
  button.onclick = () => setControls(mask);
  one('#studies').append(button);
}
one('#joint-link').onclick = () => setControls(15);

function setControls(mask, initial = false) {
  // Plate number = staging + 2 × framing + 4 × key light + 8 × exposure.
  selectedMask = mask;
  const fields = [], changes = [];
  controls.forEach((button, i) => {
    const on = Boolean(mask & (1 << i));
    button.setAttribute('aria-checked', String(on));
    if (on) {
      const field = button.dataset.field;
      if (field === 'camera') fields.push('camera.position', 'camera.orientation', 'camera.focal_length');
      else fields.push(field);
      changes.push(descriptions[i]);
    }
  });
  one('#changes').textContent = changes.length ? changes.join('   ·   ') : 'Switch on a control to change the right image.';
  showPlate(mask, changes);
  if (!initial) warmChoices();
  const study = studies.find(row => row[0] === mask);
  all('#studies button').forEach((button, i) =>
    button.setAttribute('aria-pressed', String(studies[i][0] === mask)));
  const title = document.createElement('strong');
  title.textContent = study ? study[1] : mask ? 'Custom task' : 'Fixed controls';
  one('#brief').replaceChildren(title, study ? study[3] : mask
    ? 'Your planner can use the selected controls. The other settings stay fixed.'
    : 'Choose a task or enable individual controls.');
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

for (const study of all('.camera-studies figure')) {
  const frame = study.querySelector('.comparison');
  const slider = frame.querySelector('input');
  const updateSplit = () => frame.style.setProperty('--split', slider.value + '%');
  slider.addEventListener('input', updateSplit);
  updateSplit();

  frame.querySelector('.enlarge').onclick = () => {
    const larger = frame.cloneNode(true);
    larger.querySelector('.enlarge').remove();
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

// 840 × 630 source image coordinates, key off and on in estimated lux.
const samples = [
  ["Shoulder", 408, 225, 67, 133],
  ["Sheet music", 529, 239, 95, 207],
  ["Rug", 554, 536, 113, 284],
  ["Back wall", 705, 208, 57, 285],
  ["Cabinet", 91, 393, 77, 150]
];
const labFrame = one('#probe-photo');
const probes = one('#probes');
let labPhoto = one('#probe-photo img');
let keyOn = true, extraStop = true, displayedKey = true, chosen = 0;
const pins = [], meters = [];
samples.forEach(([label, x, y], i) => {
  const pin = document.createElement('button');
  pin.style.left = x / 840 * 100 + '%';
  pin.style.top = y / 630 * 100 + '%';
  pin.textContent = i + 1;
  pin.setAttribute('aria-label', label);
  const meter = document.createElement('button');
  meter.innerHTML = `<span><b>${i+1}</b>${label}</span><i></i><output></output>`;
  pin.onclick = meter.onclick = () => { chosen = i; showReadings(); };
  pins.push(pin);
  meters.push(meter);
  labFrame.append(pin);
  probes.append(meter);
});
function showReadings() {
  samples.forEach(([name, x, y, off, on], i) => {
    const value = displayedKey ? on : off;
    const meter = meters[i];
    for (const item of [meter, pins[i]]) item.setAttribute('aria-pressed', String(chosen === i));
    meter.style.setProperty('--value', value / 300 * 100 + '%');
    meter.querySelector('output').value = value + ' lx';
  });
  const [name, , , off, on] = samples[chosen];
  one('#reading').textContent = name + ' · ' + (displayedKey ? on : off) + ' lx at both exposures. ' +
    'The key light adds about ' + (on - off) + ' lx here.';
}
// Reveal the bars once per page load. Later changes keep the measured lengths.
function fadeBars(first = false) {
  if (reduced.matches || !Element.prototype.animate) return;
  meters.forEach((meter, i) => {
    const bar = meter.querySelector('i');
    for (const animation of bar.getAnimations()) animation.cancel();
    bar.animate(first
      ? [{opacity:0, transform:'scaleX(0)'}, {opacity:1, transform:'scaleX(1)'}]
      : [{opacity:.35}, {opacity:1}],
      {duration:first ? 540 : 320, delay:i * (first ? 65 : 24), easing:'ease-out', fill:'backwards'});
  });
}
if (window.IntersectionObserver && Element.prototype.animate && !reduced.matches) {
  probes.classList.add('waiting');
  const entrance = new IntersectionObserver(entries => {
    if (!entries.some(entry => entry.intersectionRatio >= .25)) return;
    entrance.disconnect();
    probes.classList.remove('waiting');
    fadeBars(true);
  }, {threshold:.25});
  entrance.observe(probes);
}
let labRequest = 0;
const labCache = new Map([[13, labPhoto]]);
async function updateLab() {
  const request = ++labRequest;
  const mask = 1 + (keyOn ? 4 : 0) + (extraStop ? 8 : 0);
  // The task comparison owns its image nodes. Reuse the same URL, never move them.
  const next = labCache.get(mask) || new Image(720, 540);
  next.alt = 'XBot at the piano, key light ' + (keyOn ? 'on' : 'off') + (extraStop ? ', +1 EV' : ', 0 EV');
  if (!next.src) next.src = 'assets/record/' + mask + '.jpg';
  labCache.set(mask, next);
  labFrame.setAttribute('aria-busy', 'true');
  try {
    await next.decode();
    if (request !== labRequest) return;
    if (labPhoto !== next) labPhoto.replaceWith(next);
    labPhoto = next;
  } catch {
    if (request !== labRequest) return;
    labPhoto.hidden = true;
    labCache.delete(mask);
  } finally {
    if (request === labRequest) {
      labFrame.removeAttribute('aria-busy');
      displayedKey = keyOn;
      showReadings();
      if (!probes.classList.contains('waiting')) fadeBars();
    }
  }
}
buttonPair('.lab-inputs div:first-child button', i => {
  if (keyOn === Boolean(i) && !labPhoto.hidden) return;
  keyOn = Boolean(i);
  updateLab();
});
buttonPair('.lab-inputs div:last-child button', i => {
  if (extraStop === Boolean(i) && !labPhoto.hidden) return;
  extraStop = Boolean(i);
  updateLab();
});
showReadings();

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

const sampleIds = ['american_classroom', 'japanese', 'record_shop', 'hong_kong'];
function sampleScenes(i) {
  const lighting = i ? 'night' : 'day';
  one('.contact').replaceChildren();
  for (const key of sampleIds) {
    const a = document.createElement('a');
    a.href = `#scene/${key}/${lighting}`;
    a.setAttribute('aria-label', `Explore ${scenes[key]} by ${lighting} in 360°`);
    a.innerHTML = `<span class="scene-thumb">
      <img loading="lazy" src="scenes/${key}-${lighting}.jpg" alt="">
      <span class="scene-hint" aria-hidden="true">Explore 360° <svg><use href="#arrow"/></svg></span>
    </span><span class="scene-caption">${scenes[key]}</span>`;
    one('.contact').append(a);
  }
}
buttonPair('.contact-head button',sampleScenes);
sampleScenes(0);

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
      delay, duration:length, iterations, fill:'backwards',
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
      {transform:shift(0,0),easing:'ease-in-out'},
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

  let visible = false;
  function sync() {
    for (const clip of motion) {
      if (reduced.matches) clip.cancel();
      else if (visible && !document.hidden) clip.play();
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
