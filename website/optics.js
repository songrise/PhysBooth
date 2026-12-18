// Full-width companion to the photography studies. The light paths are schematic.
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
  const focusPoints = all('#sample-focus .focus-point');
  const distances = focusPoints.map(point => Number(point.dataset.distance));
  const specs = [
    {lens:'85 mm', sensor:'ISO 400', crop:[.50,.18,3], splitAt:65,
     choices:['f/1.4','f/8'], values:['60.7 mm','10.6 mm'], metric:'Entrance pupil',
     notes:['A wide opening turns the distant lamp into a large blur circle.',
            'The smaller opening shrinks the blur circle. Look for the space around the lamp.'],
     title:'Blur circle on sensor', unit:'85 mm · 1.59 m focus · model'},
    {lens:'21 mm', f:['f/1.6','f/2.2'], sensor:['ISO 3200','ISO 100'], crop:[.61,.16,3],
     choices:['1/193 s','1/8 s'], values:['5.2 ms','125 ms'], metric:'Shutter open',
     notes:['The short exposure keeps the train windows distinct.',
            'The shutter stays open about 24× longer. The moving train leaves a continuous streak.'],
     title:'Shutter timing', unit:'Relative to 125 ms'},
    {lens:'42 mm', f:'f/4.5', sensor:['ISO 100 · 1/4 s','ISO 6400 · 1/250 s'],crop:[.162,.50,4],
     choices:['ISO 100','ISO 6400'], values:['1×','64×'],metric:'Sensor readout gain',
     notes:['At 1/4 s the sensor collects more light. The readout uses unity gain.',
            'At 1/250 s the sensor collects less light. Gain amplifies both signal and noise.'],
     title:'Shadow histogram',unit:'JPEG crop · luma'},
    {lens:'41 mm', f:'f/1.6', sensor:'ISO 100',crop:[.05,.56,3],source:1,
     choices:['No filter','3-stop ND'],values:['100%','12.5%'],metric:'Light transmitted',
     notes:['With the aperture wide open, the brightest part of the cliff washes out.',
            'Three stops cut the light to one eighth. The chalk face retains detail at the same aperture.'],
     title:'Filter transmission',unit:'1/60 s · f/1.6'},
    {lens:'40 → 52 mm',sensor:'ISO 100',crop:[.338,.20,3],source:1,
     choices:['Flash off','Rear sync'],values:['Off','1/16'],metric:'Flash power',
     notes:['Ambient light records the entire zoom. The face blurs along with the lights.',
            'A brief pulse just before closing adds a sharp face over the ambient trails.'],
     title:'Flash timing',unit:'1/8 s · schematic'},
    {lens:'76 mm', f:'f/1.6', sensor:'Manual focus',crop:[.13,.60,3],
     choices:['XBot','Boat'],values:distances.map(m => m.toFixed(2)+' m'),metric:'Focus distance',
     notes:['Focus on XBot. The edges of the paper boat soften in the foreground.',
            'Focus on the boat. Its folds sharpen as XBot falls out of focus.'],
     title:'Blur by distance',unit:'76 mm · f/1.6 · model'}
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

  // Dim paths stay visible between pulses and when motion is disabled.
  function trace(d, color, phase, opacity, weight=1.3, tele='') {
    const zoom = tele ? ` data-tele="${tele}"` : '';
    const light = phase==='light-pulse';
    const narrow = light && index===0 && side===1;
    const highlight = light ? (color===gold ? '#ffcf85' : '#aceeff') : color;
    return `<path d="${d}"${zoom} stroke="${color}" opacity="${opacity}" stroke-width="${weight}"/>
      ${phase ? `<path d="${d}"${zoom} stroke="${highlight}" class="${phase}" pathLength="100"
        stroke-width="${narrow?1.8:2.8}" stroke-dasharray="${narrow?'7 113':'10 110'}" stroke-dashoffset="10" opacity="0"/>` : ''}`;
  }

  // The sensor applies ISO / 100 after shot and read noise. These curves are
  // schematic, while the histogram below is sampled from the displayed crop.
  function readout(iso) {
    if (!iso) {
      return [-1,0,1].map(i => trace(
        `M392 ${112+i*12} C456 ${112+i*12} 481 ${112+i*43} 560 ${112+i*43}`,
        i===0 ? ice : '#95bfc8','signal-pulse',i===0 ? .58 : .28
      )).join('');
    }
    // A softly tapered envelope keeps the signal anchored at both ends.
    const wave = phase => 'M392 112'+repeat(84,i=>{
      const t = (i+1)/84;
      const noise = Math.sin(83*t+phase)+.65*Math.sin(134*t-phase);
      const amplitude = (side ? 28 : 11)*Math.sin(Math.PI*t)**2;
      const y = 112 + amplitude*(Math.sin(7*Math.PI*t+phase) + (side ? .37 : .07)*noise);
      return `L${394+2*i} ${y.toFixed(2)}`;
    });
    return repeat(6,i=>`<path d="${wave((i-2.5)*.42)}" stroke="${ice}" opacity=".16"/>`)
      + trace(wave(0),ice,'signal-pulse',.93,2);
  }

  // Schematic principal planes in SVG units. The ray bends and glass share
  // these positions, including at the long end of the zoom.
  const lens = {front:113, stop:149, middle:178, rear:244, sensor:364};
  const zoomTravel = {front:-34, rear:19};

  function lensGroups() {
    // Keep the edges quiet across the beam, with more colour at the rims.
    return `<g stroke="url(#lens-edge)" stroke-width="1.22" fill="url(#lens-tint)">
      <g transform="translate(${lens.front} 112)">
        <path class="zoom-front"
          d="M4 -74 Q-44 0 4 74 H12 Q24 0 12 -74 Z"/>
      </g>
      <path transform="translate(${lens.middle} 112)" fill-opacity=".62"
        d="M-15 -59 Q6 0 -15 59 H15 Q-6 0 15 -59 Z"/>
      <g transform="translate(${lens.rear} 112)">
        <g class="zoom-rear">
          <path fill-opacity=".86" d="M-8 -65 Q-30 0 -8 65 H-2 Q24 0 -2 -65 Z"/>
          <path fill-opacity=".44" stroke-opacity=".76" d="M-2 -65 Q24 0 -2 65 H11 Q31 0 11 -65 Z"/>
        </g>
      </g>
    </g>`;
  }

  function opticalPath(spec) {
    const aperture = index===0, nd = index===3 && side, iso = index===2;
    const opening = aperture ? (side ? 9.45 : 54) : 39;
    const fStop = Array.isArray(spec.f) ? spec.f[side] : spec.f || 'f/4';
    const label = Array.isArray(spec.sensor) ? spec.sensor[side] : spec.sensor;
    // The stop sets the ray height. The front group bends rays inward, the
    // negative group spreads them, and the rear group forms the image.
    function beam(color,origin,focus) {
      const {front,stop,middle,rear,sensor} = lens;
      const path = (r,tele=false) => {
        const first = front + (tele ? zoomTravel.front : 0);
        const last = rear + (tele ? zoomTravel.rear : 0);
        const slope = r*.004;
        const chief = x => origin*(x-stop)/(focus-stop);
        const frontY = 112 + chief(first) + r + slope*(stop-first);
        const midY = 112 + chief(middle) + r - slope*(middle-stop);
        const height = r - slope*(middle-stop) + slope*.65*(last-middle);
        const rearY = 112 + chief(last) + height;
        const endY = 112 + chief(sensor) + height*(focus-sensor)/(focus-last);
        return `M0 ${112-origin} L${first} ${frontY} L${middle} ${midY} L${last} ${rearY} L${sensor} ${endY}`;
      };
      const ray = (r,emphasis) => {
        const tele = index===4 ? path(r,true) : '';
        return emphasis ? trace(path(r),color,'light-pulse',.8,1.4,tele)
          : trace(path(r),color,null,.32,1,tele);
      };
      return repeat(7,i=>ray((i-3)*opening/3,i===0||i===3||i===6));
    }
    stage.innerHTML = `<svg viewBox="0 0 560 224" aria-hidden="true">
      <defs>
        <linearGradient id="lens-tint" x1="0" y1="0" x2=".35" y2="1">
          <stop stop-color="#b5e5f9" stop-opacity=".34"/>
          <stop offset=".32" stop-color="#74b9d9" stop-opacity=".19"/>
          <stop offset=".62" stop-color="#698fae" stop-opacity=".1"/>
          <stop offset="1" stop-color="#8bc5e0" stop-opacity=".27"/>
        </linearGradient>
        <linearGradient id="lens-edge" x2="0" y2="1">
          <stop stop-color="#c1e4f3" stop-opacity=".84"/>
          <stop offset=".46" stop-color="#8bbaca" stop-opacity=".48"/>
          <stop offset="1" stop-color="#acd7e9" stop-opacity=".72"/>
        </linearGradient>
        <filter id="ray-halo" filterUnits="userSpaceOnUse" x="-10" y="20" width="390" height="184" color-interpolation-filters="sRGB">
          <feGaussianBlur stdDeviation="3.2"/>
          <feComponentTransfer><feFuncA type="linear" slope=".52"/></feComponentTransfer>
          <feMerge><feMergeNode/><feMergeNode in="SourceGraphic"/></feMerge>
        </filter>
        <clipPath id="bench-gate"><rect x="34" y="14" width="68" height="176"/></clipPath>
        <clipPath id="bench-curtain"><rect x="327" y="42" width="16" height="140"/></clipPath>
        <radialGradient id="bench-light"><stop stop-color="#fff3bd"/><stop offset=".2" stop-color="#ffb149" stop-opacity=".65"/><stop offset="1" stop-color="#ff9c42" stop-opacity="0"/></radialGradient>
      </defs>
      ${svgText(177,16,spec.lens+' · '+(aperture?spec.choices[side]:fStop),'#d8e0e3')}
      ${svgText(iso?402:378,16,label,'#d8e0e3')}
      ${index===4 ? `
        ${svgText(113,215,'40')}${svgText(252,215,'52 mm')}
        <path d="M135 209H215" stroke="#607680"/>
        <circle class="zoom-index" cx="135" cy="209" r="4" fill="${gold}"/>`
        : svgText(177,215,'Lens')}
      ${svgText(378,215,iso ? 'Sensor · '+spec.values[side]+' gain' : 'Sensor',iso ? ice : '#a4b7c0')}
      ${lensGroups()}
      ${aperture ? `<path d="M${lens.stop} 46V${112-opening} M${lens.stop} 178V${112+opening}" stroke="${gold}" stroke-width="3.5"/>` : ''}
      <g filter="url(#ray-halo)" opacity="${nd ? .25 : 1}">
        ${index===5 ? beam(ice,-11,side ? 332 : lens.sensor) : ''}
        ${aperture ? beam(ice,-11,lens.sensor) : ''}
        ${beam(gold,aperture||index===5?11:0,aperture?332:index===5&&!side?412:lens.sensor)}
      </g>
      ${nd ? repeat(7,i=>`<path d="M0 112 L68 ${112+(i-3)*opening/3*(1+.004*(lens.stop-lens.front))*68/lens.front}" stroke="${gold}" opacity=".58"/>`) : ''}
      ${index===3?`<g clip-path="url(#bench-gate)">
        <g class="nd-glass" style="transform:translateY(${side?0:-193}px)">
          <path d="M68 63V161" stroke="#84b1c7" stroke-width="8"/>${svgText(68,48,'ND 3',ice)}
        </g>
      </g>`:''}
      ${index===1||index===4?'<g clip-path="url(#bench-curtain)"><path class="curtain" d="M335 42V182" stroke="#c0ced4" stroke-linecap="butt" stroke-width="5"/></g>':''}
      <g fill="${ice}">
        ${repeat(4,i=>`<path d="M${365+i*8} 51v122" stroke="${ice}" stroke-dasharray="4 4" stroke-linecap="butt"
          stroke-width="5" opacity="${[.36,.75,.55,.3][i]}"/>`)}
        ${iso ? '<path class="read-row" d="M363 47h28" stroke="#edffff" stroke-width="3"/>' : ''}
      </g>
      <circle cx="364" cy="${aperture||index===5&&!side?123:index===5?101:112}" r="22" fill="url(#bench-light)" class="bench-hit"/>
      ${readout(iso)}
      ${index===4&&side?'<ellipse class="flash-hit" cx="367" cy="112" rx="74" ry="88" fill="url(#bench-light)" opacity=".5"/>':''}
    </svg>`;
  }

  function zoomExposure() {
    // Use the same exposure clock for the moving groups, field of view and chart.
    const sweep = (key,from,to) => [{[key]:from},{[key]:to,offset:zoomEnd},
      {[key]:to,offset:.94},{[key]:from}];
    function travel(selector,from,to) {
      frames(selector,sweep('transform',from,to),exposureTime(),'ease-in-out');
    }
    frames('[data-tele]',node=>sweep('d',
      `path("${node.getAttribute('d')}")`,`path("${node.dataset.tele}")`
    ),exposureTime(),'ease-in-out');
    travel('.zoom-front','translateX(0)',`translateX(${zoomTravel.front}px)`);
    travel('.zoom-rear','translateX(0)',`translateX(${zoomTravel.rear}px)`);
    travel('.zoom-index','translateX(0)','translateX(80px)');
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
        const f = 85, focus = 1590, near = 1000, span = 8000;
        return {max:3000, yt:[0,1400,2800], suffix:' µm', xt:['1 m','3 m','5 m','7 m','9 m'],
          marker:(focus-near)/span, hint:'Focus', curve:(x,s)=>{
            const z = near + span*x;
            return 1000*f*f*Math.abs(z-focus)/((s?8:1.4)*z*(focus-f));
          }};
      }
      case 5: {
        const f = 76, near = 1.6, span = 2;
        return {max:1200, yt:[0,600,1200],suffix:' µm',xt:['1.6 m','2.1 m','2.6 m','3.1 m','3.6 m'],
          marker:(distances[side]-near)/span, hint:side?'Boat':'XBot',
          curve:(x,s)=>{
            const z=1000*(near+span*x), focus=1000*distances[s];
            return 1000*f*f*Math.abs(z-focus)/(1.6*z*(focus-f));
          }};
      }
      case 1:
        return {max:1, yt:[0,.5,1],suffix:'×',xt:['0','25','50','75','100','125 ms'],
          marker:side?1:8/193, hint:side?'125 ms':'5.2 ms',
          curve:(x,s)=>Math.min(x,s?1:8/193)};
      case 2: {
        if (!histogram) return null;
        const max = Math.max(2,2*Math.ceil(Math.max(...histogram.flat())/2));
        return {max, yt:[0,max/2,max],suffix:'%',xt:['0','64','128','192','255'],
          count:127,curve:(x,s)=>histogram[s][Math.round(127*x)]};
      }
      case 3:
        return {max:100,yt:[0,25,50,75,100],suffix:'%',xt:['0','2','4','6 stops'],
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
      art = repeat(64,i=>`<rect x="${i%8*10-39}" y="${Math.floor(i/8)*10-39}" width="7" height="7" rx="1.5"
        fill="${ice}" opacity="${.55+(side ? .43 : .09)*Math.sin(i*i*17)}"/>`);
    } else if (index===3) {
      art = repeat(8,i=>`<path d="M-41 ${i*10-35}H-4" stroke="${gold}" stroke-width="2"/>
        <path d="M5 ${i*10-35}H41" opacity="${side&&i!==3 ? .08:1}" stroke="${gold}" stroke-width="2"/>`)+
        `<rect x="-5" y="-42" width="10" height="84" fill="#476377" stroke="${ice}" opacity="${side?1:.15}"/>`;
    } else if (index===5) {
      art = repeat(2,i=>{
        const x = i ? -20 : 20;
        const color = i ? gold : ice;
        const r = side===i ? 3 : 14;
        return `<circle cx="${x}" r="${r}" fill="${color}" fill-opacity="${side===i?1:.15}" stroke="${color}"/>
          <path d="M${x-12} -27h24M${x-12} 27h24" stroke="${color}" opacity="${side===i?1:.25}"/>`;
      });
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
    // One pass from the scene to the sensor, then from readout to the crop.
    const cycle = exposureTime();
    frames('.light-pulse',[
      {strokeDashoffset:10,opacity:0},{opacity:1,offset:.07},
      {opacity:1,offset:.39},{strokeDashoffset:-100,opacity:0,offset:.46},
      {strokeDashoffset:-100,opacity:0}
    ],cycle,'ease-in-out');
    frames('.signal-pulse',[
      {strokeDashoffset:10,opacity:0},{strokeDashoffset:10,opacity:0,offset:.52},
      {opacity:1,offset:.61},{opacity:1,offset:.89},
      {strokeDashoffset:-100,opacity:0}
    ],cycle,'ease-in-out');
    if (index===2) {
      frames('.read-row',[{transform:'translateY(0)',opacity:0,offset:0},
        {transform:'translateY(0)',opacity:0,offset:.27},{opacity:1,offset:.4},
        {opacity:1,offset:.58},{transform:'translateY(130px)',opacity:0,offset:.72},
        {transform:'translateY(130px)',opacity:0}],cycle,'ease-in-out');
    }
    if (index===1 || index===4) {
      const close = index===4 ? zoomEnd : (side ? 1 : 8/193);
      frames('.curtain',[{transform:'translateY(0px)'},{transform:'translateY(-142px)',offset:.01},
        {transform:'translateY(-142px)',offset:close-.01},{transform:'translateY(0px)',offset:close},
        {transform:'translateY(0px)'}],exposureTime(),'ease-in-out');
      frames('.bench-hit',[{opacity:0},{opacity:1,offset:.01},{opacity:1,offset:close-.01},
        {opacity:0,offset:close},{opacity:0}],exposureTime(),'ease-in-out');
      if (index===4) {
        zoomExposure();
        frames('.flash-hit',[{opacity:0},{opacity:0,offset:close*.94},{opacity:.9,offset:close*.968},
          {opacity:0,offset:close},{opacity:0}],exposureTime(),'ease-in-out');
      }
    } else {
      frames('.bench-hit',[{opacity:.16},{opacity:1,offset:.45},{opacity:.16}],cycle,'ease-in-out');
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
    const slider = studies[i].querySelector('input');
    // Follow the lamp as the divider crosses it in the aperture study.
    const next = slider ? (slider.valueAsNumber >= (specs[i].splitAt ?? 50) ? 0 : 1)
      : focusPoints.findIndex(point => point.getAttribute('aria-pressed')==='true');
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
    if (!slider) scene.src = detail[side].src;
    draw(changingSide);
  }

  tabs.forEach((tab,i)=>{
    tab.addEventListener('click',()=>{
      const previous = studies[index]?.querySelector('input');
      if (previous) stopSlide(previous);
      sync(i);
    });
    studies[i].addEventListener(studies[i]===focusStudy?'focuschange':'split',()=>sync(i));
  });
  options.forEach((button,i)=>button.onclick=()=>{
    const study=studies[index];
    if (study===focusStudy) selectFocusPoint(i);
    else glideDivider(study.querySelector('input'),i?0:100,value=>setStudySplit(study,value));
  });
  const studyName = new URLSearchParams(location.search).get('study');
  const requested = tabs.find(tab => tab.textContent.trim().toLowerCase() === studyName);
  if (requested) requested.click();
  else sync(0);
  let compact = plot.clientWidth < 520;
  new ResizeObserver(()=>{
    const next = plot.clientWidth < 520;
    if (compact!==next) { compact=next; draw(); }
  }).observe(plot);
})();
