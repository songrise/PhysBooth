// Full-width companion to the SDK photographs. The light paths are schematic.
(() => {
  const bench = one('#optical-bench');
  const studies = all('.camera-studies figure');
  const tabs = all('.camera-studies .segments button');
  const options = all('#optical-options button');
  const play = one('#bench-play');
  const stage = bench.querySelector('.instrument');
  const plot = bench.querySelector('.bench-plot svg');
  const dial = bench.querySelector('.bench-meter svg');
  const scene = bench.querySelector('.bench-scene img');
  const detail = all('.bench-detail img');
  const gold = '#ffae51', ice = '#78d9ee', lime = '#dff45b';
  const repeat = (n,fn) => Array.from({length:n},(_,i)=>fn(i)).join('');
  const svgText = (x,y,value,color='#a4b7c0',align='middle',size=12) =>
    `<text x="${x}" y="${y}" text-anchor="${align}" fill="${color}" font-size="${size}">${value}</text>`;
  const frames = (selector,keys,ms,easing='linear') => {
    for (const node of bench.querySelectorAll(selector)) {
      const steps = typeof keys === 'function' ? keys(node) : keys;
      const motion = node.animate(steps,{duration:ms,easing,iterations:Infinity,fill:'both'});
      motion.pause();
      tracks.push(motion);
    }
  };
  let index = -1, side = -1, visible = false, paused = false;
  let tracks = [], histogram;
  // Reserve the end of the zoom cycle for holding the exposure and returning to 40 mm.
  const zoomEnd = .86;
  const exposureTime = () => index===4 ? 5200 : 4200;
  // A crop is [left, top, magnification] in fractions of the original photograph.
  const specs = [
    {lens:'100 mm', sensor:'ISO 800', crop:[.535,.05,3], source:1,
     choices:['f/1.4','f/8'], values:['71.4 mm','12.5 mm'], metric:'Entrance pupil',
     notes:['A wide opening spreads an out-of-focus point across more of the sensor.',
            'The smaller opening shrinks each blur circle. Look at the lettering across the street.'],
     title:'Blur circle on sensor', unit:'100 mm · 3 m focus · model'},
    {lens:'24 mm', sensor:['ISO 3200','ISO 100'], crop:[.64,.45,3],
     choices:['1/125 s','1/4 s'], values:['8 ms','250 ms'], metric:'Shutter open',
     notes:['The shutter closes after 8 ms. The taillights barely move during the exposure.',
            'The sensor integrates 31.25× as much time. Moving lights leave a trail.'],
     title:'Collected light', unit:'Relative to 1/4 s · f/4'},
    {lens:'32 mm', sensor:['ISO 100 · 1/4 s','ISO 6400 · 1/250 s'],crop:[.49,.19,4],
     choices:['ISO 100','ISO 6400'], values:['1×','64×'],metric:'Sensor readout gain',
     notes:['At 1/4 s the sensor collects more light. The readout uses unity gain.',
            'At 1/250 s the sensor collects less light. Gain amplifies both signal and noise.'],
     title:'Shadow histogram',unit:'JPEG crop · luma'},
    {lens:'32 mm', sensor:'ISO 100',crop:[.57,.14,3],
     choices:['No filter','3-stop ND'],values:['100%','12.5%'],metric:'Light transmitted',
     notes:['With no filter, the full beam passes through. The shutter stays open for 1/4 s.',
            'At the same 1/4 s, three stops cut the light to one eighth. Matching exposure would take 2 s.'],
     title:'Filter transmission',unit:'Fixed exposure · f/4'},
    {lens:'40 → 52 mm',sensor:'ISO 100',crop:[.338,.20,3],source:1,
     choices:['Flash off','Rear sync'],values:['Off','1/16'],metric:'Flash power',
     notes:['Ambient light records the entire zoom. The face blurs along with the lights.',
            'A brief pulse just before closing adds a sharp face over the ambient trails.'],
     title:'Flash timing',unit:'1/8 s · schematic'}
  ];

  function syncMotion() {
    play.hidden = reduced.matches;
    play.setAttribute('aria-label',paused ? 'Play optical bench' : 'Pause optical bench');
    play.title = paused ? 'Play animation' : 'Pause animation';
    play.querySelector('path').setAttribute('d',paused ? 'M6 4l9 6-9 6z' : 'M7 5v10m6-10v10');
    for (const track of tracks) {
      if (reduced.matches) track.cancel();
      else if (visible && !paused && !document.hidden) track.play();
      else track.pause();
    }
  }
  play.onclick = () => { paused = !paused; syncMotion(); };
  document.addEventListener('visibilitychange',syncMotion);
  reduced.addEventListener('change',syncMotion);
  new IntersectionObserver(([entry])=>{
    visible = entry.isIntersecting;
    syncMotion();
  }).observe(bench);

  // The sensor model applies ISO / 100 to charge after shot and read noise.
  // These traces illustrate the readout. Only the histogram samples JPEG pixels.
  function readout(gain) {
    const tint = gain ? gold : ice;
    const traces = [ice,lime,gold].map((color,i)=>{
      const y = 73+i*39;
      const wave = repeat(35,j=>{
        const noise = Math.sin((i+3)*j*j*1.17)*(gain ? 10 : 1.25);
        return `L${486+2*j} ${(y+5*Math.sin(j*.49)+noise).toFixed(1)}`;
      });
      const d = `M461 112 Q467 ${y} 483 ${y} ${wave}L560 ${y}`;
      return `<path d="${d}" stroke="${color}" stroke-width="1.8" opacity=".75"/>
        <path d="${d}" stroke="${color}" stroke-width="3" pathLength="100"
          stroke-dasharray="12 88" stroke-dashoffset="${30*i}" class="bench-stream"/>`;
    }).join('');
    return `<rect x="355" y="35" width="119" height="154" rx="7" stroke="${tint}" fill="${tint}" fill-opacity=".045"/>
      <path d="M395 112H413" stroke="${tint}" stroke-width="2"/>
      <path d="M411 77L461 112L411 147Z" stroke="${tint}" stroke-width="2" fill="${tint}" fill-opacity=".13"/>
      ${svgText(438,64,gain ? '64×' : '1×',tint)}
      ${svgText(438,174,'GAIN',tint)}
      <path class="read-row" d="M363 47h23" stroke="#fff" stroke-width="3"/>
      ${traces}`;
  }

  function opticalPath(spec) {
    const opening = index === 0 ? (side ? 8.75 : 50) : 30;
    const nd = index === 3 && side;
    const iso = index === 2;
    const sensorX = iso ? 364 : 444;
    const label = Array.isArray(spec.sensor) ? spec.sensor[side] : spec.sensor;
    // The in-focus bundle meets at the sensor. The background bundle crosses earlier.
    function bundle(color,offset,focus,samples) {
      const path = n => {
        const r = n*opening;
        const end = offset*.42 + r*(focus-sensorX)/(focus-304);
        return `M0 ${112-offset} L146 ${112+r*1.1-offset*.3} L224 ${112+r} L304 ${112+r+offset*.42} L${sensorX} ${112+end}`;
      };
      const ray = n => path(2*n/(samples-1)-1);
      return `<g stroke="${color}">
        ${repeat(samples,i=>`<path d="${ray(i)}" stroke-width="${i===0||i===samples-1?1.35:.7}" opacity="${i===0||i===samples-1 ? .84:.47}"/>`)}
        ${repeat(4,i=>`<path class="bench-stream" d="${ray(i*(samples-1)/3)}" pathLength="500" stroke-width="2.4" stroke-dasharray="2 ${[123,98,248,123][i]}" stroke-dashoffset="${i*53}"/>`)}
      </g>`;
    }
    const glass = (x,w,h,bend) => `<path d="M${x} ${112-h} Q${x-bend} 112 ${x} ${112+h}h${w} Q${x+w+bend} 112 ${x+w} ${112-h}Z" fill="url(#bench-glass)" stroke="#97dfed" stroke-width=".9"/>
      <path d="M${x+2} ${117-h} Q${x+2-bend} 112 ${x+2} ${107+h}" stroke="#bdedfb" opacity=".54"/>`;
    const barrel = `<g fill="url(#bench-metal)" stroke="#647782" stroke-width=".8">
      <path d="M114 49V31h9v-5h55v4h18v5h66v-4h30v6h22v7h15v14h-36v-5h-16v-6h-86v2z"/>
      <path d="M128 28v16m50-13v12m18-6v9m66-10v9m32-6v12m20-5v9" stroke="#0a1116" stroke-width="3"/>
      ${repeat(14,i=>`<path d="M${132+i*3} 28v13" stroke="#a7b2b8" opacity=".42"/>`)}
      <path d="M119 33h58m21 4h60m13-4h18" stroke="#c0d0d5" opacity=".56"/>
      <path d="M182 31h6v16h-6z" stroke="none" fill="#fe963c"/>
      <path d="M224 48V${112-opening}h5V48" stroke="#ffb25f" fill="#bb651c"/>
    </g>`;
    stage.innerHTML = `<svg viewBox="0 0 560 224" aria-hidden="true">
      <defs>
        <clipPath id="bench-gate"><rect x="45" y="15" width="65" height="174"/></clipPath>
        <clipPath id="bench-curtain"><rect x="400" y="42" width="28" height="140"/></clipPath>
        <linearGradient id="bench-glass"><stop stop-color="#aceaf5" stop-opacity=".68"/><stop offset=".3" stop-color="#236386" stop-opacity=".35"/><stop offset=".74" stop-color="#174666" stop-opacity=".56"/><stop offset="1" stop-color="#9be1ff" stop-opacity=".68"/></linearGradient>
        <linearGradient id="bench-metal" x2="0" y2="1"><stop stop-color="#51636d"/><stop offset=".28" stop-color="#1e2931"/><stop offset=".62" stop-color="#263640"/><stop offset="1" stop-color="#0a1115"/></linearGradient>
        <radialGradient id="bench-light"><stop stop-color="#fff3bd"/><stop offset=".22" stop-color="#ffb149" stop-opacity=".72"/><stop offset="1" stop-color="#ff7526" stop-opacity="0"/></radialGradient>
        <pattern id="bench-cfa" width="8" height="8" patternUnits="userSpaceOnUse"><path fill="#f28365" d="M0 0h3v3H0z"/><path fill="#95dc83" d="M4 0h3v3H4zM0 4h3v3H0z"/><path fill="#6dbaf9" d="M4 4h3v3H4z"/></pattern>
      </defs>
      <path d="M0 112H560 M226 21V204 M${sensorX} 21V204" stroke="#a6b8be" opacity=".26" stroke-dasharray="4 5"/>
      ${svgText(226,15,spec.lens+' · '+(index===0?spec.choices[side]:'f/4'),'#cfdee3')}
      ${svgText(iso?445:454,15,label,'#cfdee3')}
      ${index===4 ? `
        ${svgText(153,216,'40','#94abba')}${svgText(315,216,'52 mm','#94abba')}
        <path d="M174 210H278" stroke="#769099"/>
        ${repeat(13,i=>`<path d="M${174+i*104/12} 210v${i%3?3:6}" stroke="#769099"/>`)}
        <circle class="zoom-index" cx="174" cy="210" r="5" fill="${gold}"/>`
        : svgText(226,216,'LENS','#94abba','middle',11)}
      ${svgText(iso?414:454,216,'SENSOR','#94abba','middle',11)}
      ${barrel}<g transform="translate(0 224) scale(1 -1)">${barrel}</g>
      <g class="zoom-front">
        ${index===4 ? repeat(2,i=>`<g transform="translate(0 ${i*224}) scale(1 ${i?-1:1})">
          <path d="M114 49V31h9v-5h55v4h11v19z" fill="url(#bench-metal)" stroke="#647782"/>
          ${repeat(14,n=>`<path d="M${132+n*3} 28v14" stroke="#8799a3"/>`)}
          <path d="M183 31v16" stroke="#fe963c" stroke-width="5"/>
        </g>`):''}
        ${glass(144,10,62,36)}${glass(181,13,61,-9)}
      </g>
      ${glass(205,4,58,14)}
      <g class="zoom-rear">${glass(251,5,61,23)}${glass(279,15,60,-10)}</g>${glass(307,4,54,22)}
      <g class="bench-rays">
      <path d="M0 112L146 ${112-opening*1.1}L224 ${112-opening}H304L${sensorX} 112L304 ${112+opening}H224L146 ${112+opening*1.1}Z" fill="#ff9a37" opacity=".09"/>
      <g opacity="${nd ? .3:1}">
        ${index===0?bundle(ice,-12,444,6):''}
        ${bundle(gold,index===0?12:0,index===0?412:sensorX,nd?2:11)}
      </g>
      </g>
      ${index===3?`<g clip-path="url(#bench-gate)"><g class="nd-glass" style="transform:translateY(${side?0:-193}px)"><rect x="71" y="41" width="12" height="142" rx="2" fill="#425d72" stroke="#b2dae2"/>${svgText(77,30,'ND 3',ice)}</g></g>
        ${nd?repeat(16,i=>`<path d="M0 112L71 ${95+i*2.25}" stroke="${gold}" opacity=".58"/>`):''}`:''}
      <g transform="translate(${sensorX-444} 0)">
      <rect x="442" y="40" width="24" height="144" rx="3" fill="#101b1f" stroke="#7296a6"/>
      <path d="M445 44h17v136h-17z" fill="url(#bench-cfa)"/>
      ${repeat(21,i=>`<path d="M467 ${52+i*6}h5" stroke="#cb9960" stroke-width="2"/>`)}
      <circle cx="444" cy="${index===0?117:112}" r="17" fill="url(#bench-light)" class="bench-hit"/>
      </g>
      ${iso ? readout(side) : [ice,lime,gold].map((color,i)=>`<path d="M472 ${89+i*23}C508 ${89+i*23} 521 ${71+i*41} 560 ${71+i*41}" stroke="${color}" opacity=".4"/>
        <path d="M472 ${89+i*23}C508 ${89+i*23} 521 ${71+i*41} 560 ${71+i*41}" stroke="${color}" class="bench-stream" stroke-dasharray="5 95" stroke-dashoffset="${30*i}" pathLength="100" stroke-width="2"/>`).join('')}
      ${index===1||index===4?'<g clip-path="url(#bench-curtain)"><path class="curtain" d="M411 42h10v140h-10z" fill="url(#bench-metal)" stroke="#92a2ab"/></g>':''}
      ${index===4&&side?'<ellipse class="flash-hit" cx="444" cy="112" rx="72" ry="90" fill="url(#bench-light)" opacity=".5"/>':''}
    </svg>`;
  }

  function zoomExposure() {
    // Use the same exposure clock for the moving groups, field of view and chart.
    const sweep = (key,from,to) => [{[key]:from},{[key]:to,offset:zoomEnd},
      {[key]:to,offset:.94},{[key]:from}];
    function travel(selector,from,to) {
      frames(selector,sweep('transform',from,to),exposureTime(),'ease-in-out');
    }
    // The first bend follows the front element from x=146 to x=108.
    frames('.bench-rays path',node=>{
      const wide = node.getAttribute('d');
      const tele = wide.replaceAll('L146 ', 'L108 ');
      return sweep('d',`path("${wide}")`,`path("${tele}")`);
    },exposureTime(),'ease-in-out');
    travel('.zoom-front','translateX(0)','translateX(-38px)');
    travel('.zoom-rear','translateX(0)','translateX(-12px)');
    travel('.zoom-index','translateX(0)','translateX(104px)');
    travel('.bench-scene i','scale(1.3)','scale(1)');
    // Keep the selected crop's centre fixed as the field narrows by 40/52.
    const [x,y,zoom] = specs[index].crop;
    const crop = scale => {
      const inset = (1/scale - 1/zoom)/2;
      return `scale(${scale}) translate(${(inset-x)*100}%,${(inset-y)*100}%)`;
    };
    travel('.bench-detail img',crop(zoom*40/52),crop(zoom));
  }

  // Measure the displayed JPEG crop, after the ISP, not the raw sensor values.
  async function measureCrop() {
    const {crop:[x,y,zoom]} = specs[2];
    await Promise.all(detail.map(img=>img.decode()));
    if (index!==2) return;
    histogram = detail.map(img=>{
      const canvas = document.createElement('canvas');
      const w = canvas.width = Math.round(img.naturalWidth/zoom);
      const h = canvas.height = Math.round(img.naturalHeight/zoom);
      const ctx = canvas.getContext('2d');
      ctx.drawImage(img,Math.round(x*img.naturalWidth),Math.round(y*img.naturalHeight),w,h,0,0,w,h);
      const data = ctx.getImageData(0,0,w,h).data;
      const bins = Array(128).fill(0);
      for (let i=0;i<data.length;i+=4) {
        const luma = .2126*data[i]+.7152*data[i+1]+.0722*data[i+2];
        bins[Math.floor(luma/2)] += 100/(w*h);
      }
      return bins;
    });
  }

  function graphData() {
    switch(index) {
      case 0: {
        // Thin lens, distances in millimetres, geometric defocus diameter in µm.
        const f = 100, focus = 3000;
        return {max:1300, yt:[0,600,1200], suffix:' µm', xt:['2 m','3 m','4 m','5 m','6 m'],
          marker:.25, hint:'Focus', curve:(x,s)=>{
            const z = 2000 + 4000*x;
            return 1000*f*f*Math.abs(z-focus)/((s?8:1.4)*z*(focus-f));
          }};
      }
      case 1:
        return {max:1, yt:[0,.5,1],suffix:'×',xt:['0','50','100','150','200','250 ms'],
          marker:side?1:8/250, hint:side?'250 ms':'8 ms',
          curve:(x,s)=>Math.min(x,s?1:8/250)};
      case 2: {
        if (!histogram) return null;
        const max = Math.max(2,2*Math.ceil(Math.max(...histogram.flat())/2));
        return {max, yt:[0,max/2,max],suffix:'%',xt:['0','64','128','192','255'],
          count:127,curve:(x,s)=>histogram[s][Math.round(127*x)]};
      }
      case 3:
        return {max:100,yt:[0,25,50,75,100],suffix:'%',xt:['0','1','2','3','4','5','6 stops'],
          marker:side ? .5:0,hint:side?'12.5%':'100%',curve:x=>100*2**(-6*x)};
      case 4:
        return {max:1,yt:[],xt:['0','25','50','75','100','125 ms'],
          marker:side ? .968:1,hint:side?'Rear sync':'Close',
          curve:(x,s)=>.15+(s ? .8*Math.exp(-(((x-.968)/.013)**2)):0)};
    }
  }

  function chart(spec) {
    const data = graphData();
    const small = plot.clientWidth < 520;
    const width = 600, height = small?216:184, left=small?86:68, right=584;
    const top = 18, bottom = height-(small?40:30);
    const size = small?18:14;
    plot.setAttribute('viewBox',`0 0 ${width} ${height}`);
    plot.setAttribute('aria-label',spec.title+' · '+spec.unit+' · '+spec.choices[side]);
    if (!data) {
      plot.innerHTML = svgText(300,90,'Reading image crop…');
      return;
    }
    const {max,yt,suffix,xt,curve,marker,hint,count=250} = data;
    const X = x=>left+(right-left)*x;
    const Y = value=>bottom-(bottom-top)*value/max;
    const points = s=>Array.from({length:count+1},(_,i)=>{
      const x=i/count;
      return X(x).toFixed(2)+','+Y(curve(x,s)).toFixed(2);
    });
    const line = points(side);
    const shape = 'M'+line.join('L');
    const grid = (yt.length?yt:[0,.5,1]).map(v=>
      `<path d="M${left} ${Y(v)}H${right}" stroke="#ffffff21"/>`+
      (yt.length?svgText(left-10,Y(v)+4,v+suffix,'#94a6b0','end',size):'')).join('');
    const ticks = xt.map((v,i)=>{
      const x=X(i/(xt.length-1));
      return `<path d="M${x} ${top}V${bottom+3}" stroke="#ffffff15"/>`+
        svgText(x,bottom+size+10,v,'#94a6b0',i===xt.length-1?'end':'middle',size);
    }).join('');
    const mark = marker===undefined?'':`
      <path d="M${X(marker)} ${top-3}V${bottom}" stroke="${lime}" opacity=".58" stroke-dasharray="3 5"/>
      <circle cx="${X(marker)}" cy="${Y(curve(marker,side))}" r="5" fill="${lime}" stroke="#102029" stroke-width="2"/>
      ${svgText(X(marker)+(marker>.7?-10:10),top+size,hint,lime,marker>.7?'end':'start',size)}`;
    plot.innerHTML = `<defs>
        <linearGradient id="plot-amber" x2="0" y2="1"><stop stop-color="#ffa041" stop-opacity=".32"/><stop offset="1" stop-color="#fa8124" stop-opacity=".015"/></linearGradient>
      </defs>
      ${grid}${ticks}
      ${repeat(61,i=>`<path d="M${X(i/60)} ${bottom}v${i%5?3:6}" stroke="#c6d8de" opacity=".36"/>`)}
      <path d="${shape}V${bottom}H${left}Z" fill="url(#plot-amber)"/>
      ${index===3?`<circle cx="${X(side?0:.5)}" cy="${Y(side?100:12.5)}" r="4" fill="${ice}"/>`:
        `<polyline points="${points(1-side).join(' ')}" stroke="${ice}" stroke-width="1.8" stroke-dasharray="5 5" opacity=".73"/>`}
      <path d="${shape}" stroke="${gold}" stroke-width="7" opacity=".09"/>
      <path d="${shape}" stroke="${gold}" stroke-width="2.5" stroke-linejoin="round"/>
      ${mark}
      <g class="plot-pointer" opacity="0"><circle r="9" fill="#ff9c3940"/><circle r="3.7" fill="#fff4cd"/></g>`;
    // Travel along the computed curve, preserving its horizontal scale.
    const cursor = plot.querySelector('.plot-pointer');
    const path = line.map((xy,i)=>({
      transform:'translate('+xy.replace(',','px,')+'px)',
      offset:i/count*(index===4 ? zoomEnd : 1),
      opacity:Math.min(1,i/5,(count-i)/5)
    }));
    if (index===4) path.push({...path[count],offset:1});
    const scan = cursor.animate(path,{duration:exposureTime(),iterations:Infinity,easing:'ease-in-out'});
    scan.pause();
    tracks.push(scan);
  }

  function meter() {
    let art = '';
    if (index===0) {
      const r = side?5:27;
      art = `<circle r="45" fill="#192329" stroke="#677882"/>
        ${repeat(72,i=>`<path transform="rotate(${i*5})" d="M0 -44v${i%6?2:4}" stroke="#83939a"/>`)}
        <circle r="38" fill="#0a1115" stroke="#556673"/>
        ${repeat(9,i=>`<path transform="rotate(${i*40})" d="M${r} ${-r*.364}L36 0A36 36 0 0 1 27.58 23.14L${r} ${r*.364}Z" fill="#36454c" stroke="#18242b"/>`)}
        <circle r="${r}" stroke="${gold}" stroke-width="1.6" fill="#141e23"/>`;
    } else if (index===1) {
      art = repeat(9,i=>`<path d="M-40 ${i*8-31}h80" stroke="#23363d" stroke-dasharray="4 4"/>
        <path d="M${-36+i*2} ${i*8-31}h${side?60:2}" stroke="${i%2?gold:'#ff7351'}" stroke-width="3" opacity="${.45+i/16}"/>`);
    } else if (index===2) {
      art = repeat(100,i=>`<rect x="${i%10*8-39}" y="${Math.floor(i/10)*8-39}" width="6" height="6" rx="1" fill="${[gold,ice,ice,lime][(i%2)+2*(Math.floor(i/10)%2)]}" opacity="${.58+(side ? .42:.06)*Math.sin(i*i*17)}"/>`);
    } else if (index===3) {
      art = repeat(8,i=>`<path d="M-41 ${i*10-35}H-4" stroke="${gold}" stroke-width="2"/>
        <path d="M5 ${i*10-35}H41" opacity="${side&&i!==3 ? .08:1}" stroke="${gold}" stroke-width="2"/>`)+
        `<rect x="-5" y="-42" width="10" height="84" fill="#476377" stroke="${ice}" opacity="${side?1:.15}"/>`;
    } else {
      art = repeat(6,i=>`<rect x="${-25-i*3}" y="${-16-i*2}" width="${50+i*6}" height="${32+i*4}" stroke="${gold}" opacity="${.26+i*.1}"/>`)+
        (side?`<path d="M5-20L-13 3H-2L-7 20 14-5H3Z" fill="${lime}"/>`:'');
    }
    dial.innerHTML = '<g transform="translate(48 48)">'+art+'</g>';
  }

  // Only interpolate between the same two lens diagrams, with matching path commands.
  function irisTransition() {
    const paths = () => bench.querySelectorAll('.instrument path, .bench-meter path, .bench-plot path');
    const before = Array.from(paths(),node=>node.getAttribute('d'));
    const radius = dial.querySelector('circle:last-child').getAttribute('r');
    const timing = {duration:570,easing:motionCurve};
    return () => {
      paths().forEach((node,i)=>{
        const after = node.getAttribute('d');
        if (before[i] !== after) node.animate({d:[`path("${before[i]}")`,`path("${after}")`]},timing);
      });
      const ring = dial.querySelector('circle:last-child');
      ring.animate({r:[radius+'px',ring.getAttribute('r')+'px']},timing);
    };
  }

  function draw(changingSide=false) {
    const animate = !reduced.matches && !paused;
    const iris = animate && changingSide && index===0 ? irisTransition() : null;
    const spec = specs[index];
    tracks.forEach(track=>track.cancel());
    tracks = [];
    bench.querySelector('.plot-title strong').textContent = spec.title;
    bench.querySelector('.plot-title span').textContent = spec.unit;
    bench.querySelector('.bench-meter strong').textContent = spec.values[side];
    bench.querySelector('.bench-meter span').textContent = spec.metric;
    one('#optical-note').textContent = spec.notes[side];
    options.forEach((b,i)=>{
      b.textContent = spec.choices[i];
      b.setAttribute('aria-pressed',String(i===side));
    });
    detail[1].style.opacity = side;
    opticalPath(spec);
    chart(spec);
    meter();
    frames('.bench-stream',node=>{
      const start = Number(node.getAttribute('stroke-dashoffset'));
      return [{strokeDashoffset:start},{strokeDashoffset:start-500}];
    },4200);
    if (index===2) {
      frames('.read-row',[{transform:'translateY(0)',opacity:0},{opacity:1,offset:.12},
        {opacity:1,offset:.88},{transform:'translateY(130px)',opacity:0}],2100,'ease-in-out');
    }
    if (index===1 || index===4) {
      const close = index===4 ? zoomEnd : (side ? 1 : .032);
      frames('.curtain',[{transform:'translateY(0px)'},{transform:'translateY(-140px)',offset:.015},
        {transform:'translateY(-140px)',offset:close-.015},{transform:'translateY(0px)',offset:close},
        {transform:'translateY(0px)'}],exposureTime(),'ease-in-out');
      frames('.bench-hit',[{opacity:0},{opacity:1,offset:.015},{opacity:1,offset:close-.015},
        {opacity:0,offset:close},{opacity:0}],exposureTime(),'ease-in-out');
      if (index===4) {
        zoomExposure();
        frames('.flash-hit',[{opacity:0},{opacity:0,offset:close*.94},{opacity:.9,offset:close*.968},
          {opacity:0,offset:close},{opacity:0}],exposureTime(),'ease-in-out');
      }
    } else {
      frames('.bench-hit',[{opacity:.52},{opacity:1},{opacity:.52}],2100,'ease-in-out');
    }
    if (iris) iris();
    else if (animate) {
      stage.querySelector('svg').animate({opacity:[.55,1]},{duration:430,easing:settleCurve});
      dial.animate({opacity:[.45,1],transform:['scale(.92)','scale(1)']},{duration:480,easing:settleCurve});
      if (index===3 && changingSide) stage.querySelector('.nd-glass').animate(
        {transform:side?['translateY(-193px)','translateY(0px)']:['translateY(0px)','translateY(-193px)']},
        {duration:520,fill:'forwards',easing:motionCurve});
    }
    syncMotion();
  }

  function sync(i) {
    const next = studies[i].querySelector('input').valueAsNumber >= 50 ? 0 : 1;
    if (index===i && next===side) return;
    const changingSide = index===i;
    side=next;
    if (index!==i) {
      index=i;
      const {crop:[x,y,zoom],source=0} = specs[i];
      const photos = [...studies[i].querySelectorAll('img')].reverse();
      scene.src = photos[source].src;
      detail.forEach((img,n)=>img.src=photos[n].src);
      const ratio = photos[0].getAttribute('width')+'/'+photos[0].getAttribute('height');
      for (const plate of bench.querySelectorAll('.bench-plate')) plate.style.aspectRatio=ratio;
      Object.assign(bench.querySelector('.bench-plate i').style,{
        left:x*100+'%',top:y*100+'%',width:100/zoom+'%',height:100/zoom+'%'
      });
      bench.style.setProperty('--zoom',zoom);
      bench.style.setProperty('--dx',-x*100+'%');
      bench.style.setProperty('--dy',-y*100+'%');
      bench.querySelector('.bench-scene span').textContent = studies[i].querySelector('.eyebrow').textContent;
      bench.querySelector('.bench-detail span').textContent = zoom+'× detail';
      if (i===2 && !histogram) measureCrop().then(()=>{
        if (index===2) draw();
      }).catch(()=>{
        if (index===2) plot.innerHTML = svgText(300,90,'Crop unavailable');
      });
    }
    draw(changingSide);
  }

  tabs.forEach((tab,i)=>{
    tab.addEventListener('click',()=>{
      if (index>=0) stopSlide(studies[index].querySelector('input'));
      sync(i);
    });
    studies[i].addEventListener('split',()=>sync(i));
  });
  options.forEach((button,i)=>button.onclick=()=>{
    const study=studies[index];
    glideDivider(study.querySelector('input'),i?0:100,value=>setStudySplit(study,value));
  });
  sync(0);
  let compact = plot.clientWidth < 520;
  new ResizeObserver(()=>{
    const next = plot.clientWidth < 520;
    if (compact!==next) { compact=next; draw(); }
  }).observe(plot);
})();
