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
// Only the named exposure exercise starts with the microphone already framed and lit.
// Individual switches always address the original 16 captures directly.
let fixedMask = 0;
// The example can show a subset of the actions allowed by the selected task.
let shownMask = 0;
const replayDelay = 2000;
let playTimer;
const playShot = one('#play-shot');
const shotSteps = all('.shot-steps [data-bit]');
const controls = all('.toggles [role="switch"]');
let variant = one('#variant');
const variantLabel = one('#variant-label');
const plates = new Map([[0, variant]]);

// Keep the image nodes so switching back never depends on HTTP cache policy.
function plate(mask) {
  if (!plates.has(mask)) {
    const img = new Image(1440, 900);
    img.fetchPriority = mask === selectedMask ? 'high' : 'low';
    img.src = 'assets/theatre/' + mask + '.jpg?v=micStudy1';
    plates.set(mask, img);
  }
  return plates.get(mask);
}

const scrub = one('#scrub');
const shotFrame = one('.shot-frame');
const readout = all('.shot-readout span');
// The move is rendered along the camera path for the unlit singer (plates 1 → 3).
const reframe = one('#reframe');
function endMove() {
  reframe.hidden = true;
  reframe.pause();
}
reframe.onended = reframe.onerror = endMove;
let revision = 0;
function stopShot() {
  endMove();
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
playShot.onclick = () => {
  if (playShot.getAttribute('aria-pressed') === 'true') return stopShot();
  if (!navigator.connection?.saveData) {
    for (const step of enabledSteps()) {
      const bit = Number(step.dataset.bit);
      plate(fixedMask | (bit ? selectedMask & (2*bit-1) : 0));
    }
  }
  playShot.setAttribute('aria-pressed','true');
  playShot.textContent = 'Pause';
  const next = nextStep();
  if (!next) showPlate(0);
  else showStep(Number(next.dataset.bit));
};
// Ignore quick scrolls and defer to any manual changes made before playback.
function playOnceInView(element, button, getRevision, delay = 400) {
  if (reduced.matches || navigator.connection?.saveData) return;
  const initial = getRevision();
  const threshold = .62;
  let timer;
  new IntersectionObserver((entries, observer) => {
    clearTimeout(timer);
    if (entries[entries.length-1].intersectionRatio < threshold) return;
    timer = setTimeout(() => {
      observer.disconnect();
      if (getRevision()===initial && !document.hidden && !reduced.matches) button.click();
    }, delay);
  }, {threshold}).observe(element);
}

function stopOutside(element, stop, threshold = 0) {
  window.addEventListener('hashchange', stop);
  document.addEventListener('visibilitychange', () => { if (document.hidden) stop(); });
  new IntersectionObserver(entries => {
    const entry = entries[entries.length-1];
    if (!entry.isIntersecting || entry.intersectionRatio < threshold) stop();
  }, {threshold}).observe(element);
}
stopOutside(shotFrame, stopShot, .05);

// Both demos highlight only visible changes, then fade back to the field’s own color.
function updateReadout(el, value) {
  el.getAnimations().forEach(animation => animation.cancel());
  const previous = el.textContent;
  if (previous === value) return;
  el.textContent = value;
  if (!previous || reduced.matches) return;
  const highlight = {
    color: 'var(--lime)',
    backgroundColor: '#dff45b26',
    boxShadow: 'inset 0 0 0 1.5px var(--lime), 0 0 .6em #dff45b40'
  };
  el.animate([highlight, {...highlight, offset:.62}, {}], {duration:1350, easing:'ease-out'});
}

function showPlate(mask) {
  endMove();
  shownMask = mask;
  const token = ++revision;
  const visible = mask | fixedMask;
  const img = plate(visible);
  variantLabel.textContent = '';
  const steps = enabledSteps();
  const activeStep = steps.findLast(b => Number(b.dataset.bit) & mask) || steps[0];
  const idx = steps.indexOf(activeStep);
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
    if (!img.naturalWidth) {
      stopShot();
      plates.delete(visible);
      variantLabel.textContent = 'Image unavailable. Select the step again to retry.';
      return;
    }
    const move = !reduced.matches && visible === 3 && variant === plates.get(1) && reframe.readyState >= 3;
    if (variant !== img) {
      variant.removeAttribute('id');
      img.id = 'variant';
      shotFrame.querySelector('.departing')?.remove();
      if (move) {
        reframe.currentTime = 0;
        reframe.hidden = false;
        reframe.play().catch(() => { if (token === revision) endMove(); });
      } else if (!reduced.matches && playShot.getAttribute('aria-pressed')==='true') {
        const old = variant.cloneNode();
        old.className = 'departing';
        old.alt = '';
        variant.after(old);
        old.animate({opacity:[1,0]},{duration:420,easing:motionCurve}).onfinish = () => old.remove();
      }
      variant.replaceWith(img);
      variant = img;
    }
    const portrait = Boolean(visible & 1);
    const framed = Boolean(visible & 2);
    const lit = Boolean(visible & 4);
    const exposed = Boolean(visible & 8);
    const iso = exposed ? 'ISO 200' : framed ? 'ISO 3200' : 'ISO 320';
    const shutter = framed ? (exposed ? '1/30 s' : '1/929 s') : (exposed ? '1/8 s' : '1/28 s');
    const lens = framed ? (portrait ? '53 mm' : '70 mm') : '37 mm';
    const light = !lit ? 'Ambient' : portrait ? 'Stage lights' : 'Rim light';
    const subject = portrait ? 'XBot singing at the microphone' : 'A vintage microphone on an empty stage';
    const view = !framed ? 'seen from the balcony' : portrait ? 'seen from below' : 'in close-up with the drums out of focus';
    img.alt = subject + ' ' + view + '. ' + [light, lens, iso, shutter].join(', ');
    const values = [exposed ? 'M' : 'A', shutter, 'f/4.5', iso, lens, light];
    readout.forEach((el,i) => updateReadout(el, values[i]));
    const next = nextStep();
    shotFrame.classList.toggle('finished', !next && mask !== 0);
    if (playShot.getAttribute('aria-pressed') === 'true') {
      // A custom sequence can end with the camera move itself.
      const delay = move ? 2350 : next ? 1650 : 0;
      playTimer = next
        ? setTimeout(() => showStep(Number(next.dataset.bit)), delay)
        : setTimeout(() => showPlate(0), delay + replayDelay);
    }
  }
  if (img.complete) return show();
  shotFrame.setAttribute('aria-busy','true');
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
    if (!reduced.matches && !navigator.connection?.saveData) reframe.preload = 'auto';
    warmChoices();
  }, {rootMargin: '360px'});
  nearby.observe(one('.workbench'));
}

// The masks describe illustrative plates. A named task uses the SDK preset,
// including automatic controls and any capabilities beyond the four switches.
const studies = [
  [15, 'Joint planning', 'joint', 'Frame the singer from below and add stage lights. Switch to manual exposure for a brighter portrait with less grain.'],
  [14, 'Microphone still life', null, 'Frame the microphone against the drums. Light the grille from the side and trace its edge in blue. Lower ISO to clean up the shadows.'],
  [2, 'Viewfinder planning', 'composition_only', 'Move in from the balcony. Focus on the microphone at 70 mm and let the drums fall out of focus.'],
  [1, 'Subject staging', 'staging_only', 'Place the singer at the microphone with both hands around it. Keep the wide view.'],
  [3, 'Pose + camera', null, 'Frame the singer on the left, with the drums behind them on the right.'],
  [4, 'Lighting', 'lighting_only', 'Keep the balcony view. Light the microphone and watch the pool of blue light form on the stage.'],
  [8, 'Exposure', 'exposure_only', 'Start with the microphone framed and lit. Lower ISO from 3200 to 200 and slow the shutter to 1/30 s. Compare the grain in the curtain.'],
  [12, 'Lighting + exposure', 'lighting_exposure', 'Light the microphone and bring out the red curtains with a brighter exposure.']
];
const studyMenu = one('#studies');
for (const [mask,name] of studies) studyMenu.add(new Option(name,mask));
const custom = new Option('Custom task','custom');
custom.disabled = true;
studyMenu.add(custom);
studyMenu.onchange = () => {
  const task = Number(studyMenu.value);
  setControls(task, {fixed:task===8 ? 6 : 0});
};

function setControls(mask, {initial=false, fixed=0} = {}) {
  // Plate number = staging + 2 × framing + 4 × key light + 8 × exposure.
  selectedMask = mask;
  fixedMask = fixed;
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
  showPlate(initial ? 0 : mask);
  if (!initial) warmChoices();
  const study = studies.find(row => row[0] === mask && (mask!==8 || fixedMask));
  custom.textContent = mask ? 'Custom task' : 'Fixed controls';
  studyMenu.value = study ? String(mask) : 'custom';
  one('#brief').textContent = study ? study[3] : mask
    ? 'Your planner can use the selected controls.'
    : 'Choose a task or enable individual controls.';
  const preset = study?.[2];
  if (!preset && (mask & 2) && !(mask & 1)) fields.push('camera.focus');
  const args = fields.map(key => '    "' + key + '",').join('\n');
  const task = preset ? '"' + preset + '"' : 'Task(controllable=[' + (args ? '\n' + args + '\n' : '') + '])';
  one('#permissions').textContent = `from physbooth import PhysBooth${preset ? '' : ', Task'}

task = ${task}
with PhysBooth(
    "vintage_theatre", actor=${mask & 1 ? '"XBot"' : 'None'}, initial_viewport="balcony",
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
setControls(15, {initial:true});
playOnceInView(shotFrame, playShot, () => revision, 1450);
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

// Both the inline and enlarged view use the same two manual focus distances.
const focusStudy = one('#sample-focus');
function setFocusView(view,index) {
  const points = view.querySelectorAll('.focus-point');
  points.forEach((point,i) => point.setAttribute('aria-pressed',String(i===index)));
  // The near capture is the background layer.
  view.querySelectorAll('img').forEach((img,i) => img.setAttribute('aria-hidden',String(i===index)));
  return points[index].dataset.distance;
}
function selectFocusPoint(index) {
  for (const view of all('.study-frame .focus-view')) {
    const distance = setFocusView(view,index);
    view.closest('.study-frame').querySelector('output').textContent = 'MF · ' + distance + ' m';
  }
  focusStudy.dispatchEvent(new Event('focuschange'));
}
function bindFocusPoints(root, select = selectFocusPoint) {
  root.querySelectorAll('.focus-point').forEach((point,i) => {
    point.onclick = () => select(i);
  });
}
bindFocusPoints(focusStudy);
focusStudy.querySelector('.focus-meta button').onclick = () => {
  const larger = focusStudy.querySelector('.study-frame').cloneNode(true);
  larger.querySelector('.focus-meta button').remove();
  bindFocusPoints(larger);
  one('#detail-title').textContent = focusStudy.querySelector('h3').textContent;
  detailFigure.replaceChildren(larger);
  detail.showModal();
};

for (const study of all('.camera-studies figure')) {
  if (study === focusStudy) continue;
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

// Projected locations of the five surface probes, in 960 × 720 image coordinates.
const samples = [
  ['Left cheek',321,330], ['Right cheek',422,294],
  ['L. shoulder',165,528], ['R. shoulder',493,514], ['Records',839,468]
];
const labFrame = one('#probe-photo');
const probes = one('#probes');
const angle = one('#azimuth'), radius = one('#radius');
const map = one('#light-map');
const beam = one('#beam');
const keyButtons = all('.lab-inputs div:first-child button');
let labPhoto = one('#probe-photo img');
let keyOn = true, extraStop = true, chosen = 0;
let luxTable, luxMax, labRequest = 0;
const lightSetting = () => keyOn ? angle.value+'_'+radius.value : 'off';
let displayedLight = lightSetting();
const pins = [], meters = [];
samples.forEach(([label,x,y],i) => {
  const pin = document.createElement('button');
  // Both cheek values stay visible outside the face as the light crosses it.
  const anchor = i===0 ? 144 : i===1 ? 816 : x;
  if (anchor !== x) {
    const leader = document.createElement('i');
    leader.className = 'probe-leader';
    leader.style.left = x/960*100+'%';
    leader.style.top = y/720*100+'%';
    leader.style.width = Math.abs(x-anchor)/960*100+'%';
    if (anchor < x) leader.style.transform = 'translateX(-100%)';
    else leader.style.transform = 'translateX(100%) scaleX(-1)';
    labFrame.append(leader);
    pin.className = 'cheek';
  }
  pin.style.left = anchor/960*100 + '%';
  pin.style.top = y/720*100 + '%';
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
// Camera exposure changes only the photograph. Each light setup has one
// set of incident-light estimates, including the ambient and rim light.
function showReadings() {
  const values = luxTable?.[displayedLight];
  meters.forEach((meter,i) => {
    for (const item of [meter,pins[i]]) item.setAttribute('aria-pressed',String(chosen===i));
    meter.style.setProperty('--value', values ? 100*values[i]/luxMax+'%' : '0%');
    const label = samples[i][0];
    meter.querySelector('output').value = values ? Math.round(values[i])+' lx' : '—';
    if (values) pins[i].dataset.lux = meter.querySelector('output').value;
    else delete pins[i].dataset.lux;
    pins[i].setAttribute('aria-label',values ? label+' · '+pins[i].dataset.lux : label);
  });
  const ratio = one('#cheek-ratio');
  const reading = one('#reading');
  if (!values) {
    ratio.textContent = '—';
    reading.textContent = displayedLight ? 'Illuminance unavailable.' : 'Image unavailable. Select another position.';
    return;
  }
  const [left,right] = values;
  ratio.textContent = (Math.max(left,right)/Math.min(left,right)).toFixed(1)+'∶1';
  const added = Math.round(values[chosen] - luxTable.off[chosen]);
  const contribution = displayedLight === 'off' ? 'Key light off' : '+'+added+' lx from the key';
  reading.textContent = samples[chosen][0]+' · '+contribution+'. Changing exposure leaves the lux reading unchanged.';
}
const mapScale = 106 / Number(radius.max); // Outer arc in SVG units per centimetre
function updatePlan() {
  const a = angle.valueAsNumber*Math.PI/180;
  const r = radius.valueAsNumber*mapScale;
  const x = 150+r*Math.sin(a), y = 18+r*Math.cos(a);
  const dx = Math.cos(a)*24, dy = Math.sin(a)*24;
  beam.children[0].setAttribute('d', 'M'+x+' '+y+'L'+(150-dx)+' '+(18+dy)+' L'+(150+dx)+' '+(18-dy)+'Z');
  beam.children[1].setAttribute('d','M150 18L'+x+' '+y);
  for (const dot of beam.querySelectorAll('circle')) {
    dot.setAttribute('cx',x);
    dot.setAttribute('cy',y);
  }
  beam.classList.toggle('off', !keyOn);
  angle.nextElementSibling.value = angle.value+'°';
  radius.nextElementSibling.value = (radius.value/100).toFixed(2)+' m';
  radius.setAttribute('aria-valuetext',radius.nextElementSibling.value);
  angle.setAttribute('aria-valuetext',angle.nextElementSibling.value);
  keyButtons.forEach((b,i)=>b.setAttribute('aria-pressed',String(Boolean(i)===keyOn)));
}
async function updateLab() {
  updatePlan();
  const request = ++labRequest;
  const sample = lightSetting();
  const url = 'assets/ariel/'+sample+'_'+Number(extraStop)+'.jpg?v=isp1219';
  const next = new Image(960,720);
  next.src = url;
  next.alt = 'Ariel, key light '+(keyOn ? angle.value+'°, radius '+radius.value/100+' m' : 'off')+(extraStop?', +1 EV':', 0 EV');
  try {
    await next.decode();
    if (request !== labRequest) return;
    labPhoto.replaceWith(next);
    labPhoto = next;
    displayedLight = sample;
    showReadings();
  } catch {
    if (request !== labRequest) return;
    labPhoto.hidden = true;
    displayedLight = null;
    showReadings();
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
  radius.value = Math.hypot(dx,dy)/mapScale;
  if (!keyOn || last!==angle.value+':'+radius.value) relight();
}
map.onpointerdown = e => { if (!e.button) { map.setPointerCapture(e.pointerId); dragLight(e); } };
map.onpointermove = dragLight;
buttonPair('.lab-inputs div:first-child button', i => { keyOn=!!i; updateLab(); });
buttonPair('.lab-inputs div:last-child button', i => { extraStop=!!i; updateLab(); });
updatePlan();
labPhoto.addEventListener('error', () => { if (!labRequest) updateLab(); }, {once:true});
fetch('assets/ariel/lux.json?v=side4').then(response => {
  if (!response.ok) throw new Error('Missing illuminance table');
  return response.json();
}).then(table => {
  luxTable = table;
  luxMax = Math.ceil(Math.max(...Object.values(table).flat())/1000)*1000;
  one('#lux-scale').textContent = '0 – '+luxMax+' lx';
  showReadings();
}).catch(() => showReadings());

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
  bakery_cafe: 'Bakery Cafe', boutique_street: 'Boutique Street', hong_kong: 'Hong Kong',
  kyoto_pagoda_street: 'Kyoto Pagoda Street', record_shop: 'Record Shop', curved_staircase: 'Curved Staircase'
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
  one('.sdk-output figcaption').textContent = index ? 'subway.jpg · M · 1/8 s' : 'Auto · 1/520 s · ISO 3200';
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
