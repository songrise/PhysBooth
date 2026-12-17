// Register independent chapters so each page and parameter has a shareable URL.
(() => {
  const guides = [
    ['Camera Manual', ['manual','manual-framing','manual-exposure','manual-focus','manual-filters','manual-flash']],
    ['Python SDK', ['docs','sdk-scenes','sdk-loop','tasks','sdk-camera','sdk-staging','sdk-lighting','sdk-capture','sdk-replay']]
  ];
  const references = [
    ['Configuration', ['ref-session','ref-simulation','ref-equipment','ref-task']],
    ['Planner interface', ['api']]
  ];
  const related = {
    'ref-session':'docs', 'ref-simulation':'sdk-capture',
    'ref-equipment':'sdk-lighting', 'ref-task':'tasks', api:'sdk-loop'
  };
  const extraChapters = new Map();
  for (const page of document.querySelectorAll('section[data-ref-group]')) {
    const group = page.dataset.refGroup;
    if (!extraChapters.has(group)) extraChapters.set(group, []);
    extraChapters.get(group).push(page.id);
    related[page.id] = page.dataset.guide;
  }
  references.push(...extraChapters);
  const books = [...guides, ...references];
  function interfaceName(name) {
    if (name === 'Configuration') return name;
    return ['Planner interface','Camera','Actor','Lighting'].includes(name)
      ? 'Planner interface' : 'SDK interface';
  }
  const lookups = {
    manual: ['ref-equipment/camera-profiles','Camera profiles'],
    'manual-framing': ['ref-camera-place-spherical','Choose a viewpoint by angle and distance'],
    'manual-filters': ['ref-equipment/filters','Available lens filters'],
    'manual-exposure': ['ref-equipment/camera-settings','ISO and shutter options'],
    'manual-focus': ['ref-camera-camera-meter-human','Meter a body landmark'],
    'manual-flash': ['ref-equipment/on-camera-flash','Flash settings'],
    docs: ['ref-session','All session options'],
    'sdk-scenes': ['ref-session/initial_viewport','Starting views and lighting'],
    'sdk-loop': ['ref-task/observation-policy','What your planner can see'],
    tasks: ['ref-task/permission-fields','All task permissions'],
    'sdk-camera': ['api/look_at_body_part','Framing parameters'],
    'sdk-staging': ['ref-session/optional-staging','Staging options'],
    'sdk-lighting': ['ref-equipment/portable-devices','Light types and limits'],
    'sdk-capture': ['ref-session/rendering','Render presets and sample limits'],
    'sdk-replay': ['ref-task/activation-rules','Task changes and checkpoints']
  };
  const byId = id => document.getElementById(id);
  const titles = new Map();
  const chapters = [];
  const version = byId('ref-session').dataset.version;
  const refIds = references.flatMap(([,items]) => items);
  const element = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text) node.textContent = text;
    return node;
  };
  function link(id, title) {
    const a = element('a','',title);
    a.href = '#' + id;
    return a;
  }
  for (const [book, ids] of books) {
    for (const id of ids) {
      const section = byId(id);
      const title = id === 'docs' ? 'Quick start' : section.querySelector('h1').textContent;
      titles.set(id,title);
      chapters.push({id,book,title,body:id === 'api' ? 'API reference action catalog planner permissions' : section.textContent});
    }
  }

  function makeSearch(box) {
    const input = box.querySelector('input');
    const results = box.querySelector('.doc-results');
    function showMatches() {
      const query = input.value.trim().toLowerCase();
      results.replaceChildren();
      results.hidden = !query;
      if (!query) return;
      const score = c => {
        const label = c.title.toLowerCase();
        if (label === query) return 4;
        if (label.startsWith(query)) return 3;
        if (label.includes(query)) return 2;
        const text = [c.book,label,c.body].join(' ').toLowerCase().replace(/[._-]/g,' ');
        return Number(query.split(/[\s._-]+/).every(word => text.includes(word)));
      };
      const matches = chapters.map(c => [c,score(c)]).filter(([,s]) => s)
        .sort((a,b) => b[1]-a[1]);
      for (const [c] of matches) {
        const a = link(c.id,c.title);
        a.append(element('small','',c.book));
        results.append(a);
      }
      if (!matches.length) results.textContent = 'No matches. Try “flash” or “lighting”.';
    }
    input.onfocus = showMatches;
    input.oninput = showMatches;
    box.onkeydown = e => {
      if (e.key === 'Enter' && e.target === input) results.querySelector('a')?.click();
      if (e.key === 'Escape') {
        input.focus();
        results.hidden = true;
      }
      if (['ArrowDown','ArrowUp'].includes(e.key) && !results.hidden) {
        e.preventDefault();
        const node = e.target === input ? results.firstElementChild :
          e.key === 'ArrowDown' ? e.target.nextElementSibling : e.target.previousElementSibling || input;
        node?.focus();
      }
    };
    box.addEventListener('focusout', e => {
      if (!box.contains(e.relatedTarget)) results.hidden = true;
    });
    results.onclick = () => { results.hidden = true; input.value = ''; };
  }
  const originalSearch = document.querySelector('#guides .doc-search');
  originalSearch.lastElementChild.classList.add('doc-results');
  makeSearch(originalSearch);

  function outline(page, article, title) {
    const toc = element('div','on-page');
    toc.append(element('b','','On this page'));
    for (const head of article.querySelectorAll('h2')) {
      const text = head.textContent;
      head.id = page.id + '/' + text.toLowerCase().replace(/[^a-z0-9]+/g,'-');
      toc.append(link(head.id,text));
      chapters.push({id:head.id,book:title,title:text,body:''});
    }
    for (const row of article.querySelectorAll('[data-key]')) {
      row.id = page.id + '/' + row.dataset.key;
      chapters.push({id:row.id,book:title,title:row.dataset.key,body:row.textContent});
    }
    for (const table of article.querySelectorAll('table')) {
      const wrap = element('div','table-scroll');
      table.before(wrap);
      wrap.append(table);
      if (page.id === 'ref-simulation') continue;
      for (const row of table.querySelectorAll('tbody tr')) {
        const key = row.cells[0].textContent.trim();
        const rowId = page.id + '/' + key.toLowerCase().replace(/[^a-z0-9_]+/g,'-');
        if (byId(rowId) || article.querySelector('[id="'+rowId+'"]')) continue;
        row.id = rowId;
        row.cells[0].replaceChildren(link(rowId,key));
        chapters.push({id:rowId,book:title,title:key,body:row.textContent});
      }
    }
    toc.append(element('b','','Related guide'),link(related[page.id],titles.get(related[page.id])+' ↗'));
    page.append(toc);
  }

  for (const [book, ids] of books) {
    ids.forEach((id,i) => {
      const page = byId(id);
      const isRef = refIds.includes(id);
      const options = isRef ? references : guides;
      page.classList.add('reader');
      const article = document.createElement('article');
      article.append(...page.childNodes);
      const sidebar = element('div','guide-toc');
      if (!isRef) sidebar.append(link('guides','← All guides'));
      let parent = sidebar;
      for (const [name,items] of options) {
        const section = isRef && interfaceName(name);
        if (section && section !== 'Configuration' && parent.getAttribute('aria-label') !== section) {
          parent = element('div','interface-group');
          parent.setAttribute('role','group');
          parent.setAttribute('aria-label',section);
          parent.append(element('b','',section));
          sidebar.append(parent);
        }
        const group = name === 'Planner interface' ? parent : document.createElement('details');
        if (group !== parent) {
          group.open = name === book || name === 'Configuration';
          group.append(element('summary','',name));
          parent.append(group);
        }
        for (const chapter of items) {
          const a = link(chapter,titles.get(chapter));
          if (extraChapters.has(name)) a.textContent = a.textContent.replaceAll('_', '_\u200b');
          if (id === chapter) a.setAttribute('aria-current','page');
          group.append(a);
        }
      }
      const heading = element('div','guide-path');
      heading.append(isRef ? link('ref-session','Docs') : link('guides','Guides'),
        ' / ',link(ids[0],book));
      if (isRef) heading.append(element('small','sdk-version','v'+version));
      const box = originalSearch.cloneNode(true);
      const input = box.querySelector('input');
      box.querySelector('label').htmlFor = input.id = 'search-' + id;
      input.setAttribute('aria-controls', box.lastElementChild.id = 'results-' + id);
      input.placeholder = 'Search docs';
      makeSearch(box);
      const tools = element('div','doc-tools');
      tools.append(heading,box);
      const select = document.createElement('select');
      select.setAttribute('aria-label','Go to chapter');
      for (const [name,items] of options) {
        const group = document.createElement('optgroup');
        group.label = isRef && extraChapters.has(name) ? interfaceName(name)+' / '+name : name;
        for (const item of items) group.append(new Option(titles.get(item),item,false,item === id));
        select.append(group);
      }
      select.onchange = () => { location.hash = select.value; select.value = id; };
      article.querySelector(':scope > .kicker')?.remove();
      article.prepend(tools,select);
      if (!isRef) {
        const [target,label] = lookups[id];
        const more = element('div','guide-more');
        more.append(element('span','','Docs'),link(target,label+' →'));
        article.append(more);
      }
      const turn = element('div','turn-page');
      const order = isRef ? refIds : ids;
      const index = isRef ? order.indexOf(id) : i;
      if (index) turn.append(link(order[index-1],'← '+titles.get(order[index-1])));
      const next = order[index+1] || (book === 'Camera Manual' ? 'docs' : 'guides');
      turn.append(link(next,(titles.get(next) || 'All guides')+' →'));
      article.append(turn);
      page.append(sidebar,article);
      if (page.classList.contains('sdk-ref')) outline(page,article,titles.get(id));
    });
  }

  let active;
  function trackHeading() {
    const links = document.querySelectorAll('.sdk-ref:not([hidden]) .on-page a[href*="/"]');
    if (!links.length) return;
    let current = links[0];
    for (const a of links) {
      if (byId(a.hash.slice(1)).getBoundingClientRect().top <= innerHeight * .28) current = a;
    }
    if (innerHeight + scrollY >= document.documentElement.scrollHeight - 3) current = links[links.length-1];
    if (active === current) return;
    active?.removeAttribute('aria-current');
    current.setAttribute('aria-current','location');
    active = current;
  }
  window.addEventListener('scroll',trackHeading,{passive:true});
  window.addEventListener('hashchange',() => requestAnimationFrame(trackHeading));
  requestAnimationFrame(trackHeading);

  for (const demo of document.querySelectorAll('.rig-demo')) {
    const panels = demo.querySelectorAll('.rig-panel');
    const buttons = demo.querySelectorAll('.rig-options button');
    buttons.forEach((btn, index) => {
      btn.onclick = () => {
        buttons.forEach(b => b.setAttribute('aria-pressed', String(b === btn)));
        panels.forEach((panel, i) => { panel.hidden = index !== i; });
      };
    });
  }

  const viewer = element('dialog','plate-viewer');
  viewer.setAttribute('aria-label','Compare captures');
  const close = element('button','dismiss','×');
  close.setAttribute('aria-label','Close');
  close.onclick = () => viewer.close();
  viewer.onclick = e => { if (e.target === viewer) viewer.close(); };
  const large = document.createElement('img');
  const choices = element('div','plate-choices');
  viewer.append(close,large,choices);
  document.body.append(viewer);
  for (const group of document.querySelectorAll('.sim-plates, .ref-pair, .rig-layout')) {
    const tabs = [];
    for (const fig of group.querySelectorAll('figure')) {
      const image = fig.querySelector('img');
      const title = fig.querySelector('figcaption').textContent;
      const open = element('button');
      open.setAttribute('aria-label','Enlarge '+title);
      open.setAttribute('aria-haspopup','dialog');
      image.before(open);
      open.append(image);
      const choice = element('button','',title);
      tabs.push(choice);
      choice.onclick = () => {
        large.src = image.dataset.full || image.src;
        large.alt = image.alt;
        for (const b of tabs) b.setAttribute('aria-pressed',String(b === choice));
      };
      open.onclick = () => {
        choices.replaceChildren(...tabs);
        choices.hidden = tabs.length === 1;
        choice.click();
        viewer.showModal();
      };
    }
  }
  window.addEventListener('hashchange',() => viewer.close());


  // Reuse the exact captures and settings shown in Docs, including asset revisions.
  function setupLesson(panel, source) {
    const photos = [...source.querySelectorAll('img')].map(img => img.cloneNode());
    const labels = [...source.querySelectorAll('figcaption')].map(c => c.textContent);
    const focus = panel.dataset.topic === 'focus';
    const figure = element('figure','manual-photo');
    const frame = element('div','comparison');
    frame.append(photos[1],photos[0]);
    const caption = element('figcaption');
    const choices = labels.map(label => element('button','',label));
    caption.append(...choices);
    const targets = [];
    const range = element('input');
    range.type = 'range';
    range.value = panel.dataset.split || 50;
    range.setAttribute('aria-label',labels[0]+' on the left, '+labels[1]+' on the right');
    function compare(value) {
      frame.style.setProperty('--split',value+'%');
      // The spot belongs to the right capture, at UV (0.38, 0.62) from bottom left.
      if (panel.dataset.topic === 'meter') frame.classList.toggle('show-spot',value < 35);
      range.value = value;
      range.setAttribute('aria-valuetext',range.value+'% '+labels[0]+', '+(100-range.value)+'% '+labels[1]);
      choices.forEach((button,i) => {
        const active = value === (i ? 0 : 100);
        button.setAttribute('aria-pressed',String(active));
        targets[i]?.setAttribute('aria-pressed',String(active));
      });
    }
    if (focus) {
      for (const label of labels) {
        const point = element('button','focus-target');
        point.setAttribute('aria-label','Focus on '+label);
        targets.push(point);
        frame.append(point);
      }
    } else {
      const divider = element('span','divider');
      divider.setAttribute('aria-hidden','true');
      frame.append(divider,range);
      range.onpointerdown = () => stopSlide(range);
      range.oninput = () => {
        stopSlide(range);
        compare(range.valueAsNumber);
      };
    }
    choices.forEach((button,i) => {
      button.onclick = () => glideDivider(range,i ? 0 : 100,compare);
      if (targets[i]) targets[i].onclick = button.onclick;
    });
    compare(focus ? 100 : range.valueAsNumber);
    figure.append(frame,caption);
    const description = element('div','lesson-copy');
    description.append(...panel.childNodes);
    if (panel.dataset.shot) {
      description.append(link('ref-camera-'+panel.dataset.shot,'See the code in Docs →'));
    }
    panel.append(figure,description);
    return photos;
  }

  for (const lab of document.querySelectorAll('.manual-lab')) {
    const page = lab.closest('.page');
    const panels = [...lab.children];
    const tabs = element('div','segments');
    tabs.setAttribute('role','group');
    tabs.setAttribute('aria-label',lab.getAttribute('aria-label'));
    const buttons = [];
    const hint = element('small','','Drag the divider or select a setting.');
    lab.prepend(tabs,hint);
    panels.forEach((panel,i) => {
      const {topic,label,shot} = panel.dataset;
      const button = element('button','',label);
      panel.id = page.id+'/'+topic;
      button.setAttribute('aria-controls',panel.id);
      buttons.push(button);
      tabs.append(button);
      const source = byId('ref-camera-'+shot)?.querySelector('.ref-pair');
      if (source) {
        const photos = setupLesson(panel,source);
        if (!i) {
          const thumbnail = photos[1].cloneNode();
          thumbnail.removeAttribute('srcset');
          thumbnail.removeAttribute('sizes');
          thumbnail.removeAttribute('height');
          thumbnail.alt = '';
          document.querySelector('.shot-index [href="#'+page.id+'"]').prepend(thumbnail);
        }
      }
      chapters.push({id:panel.id,book:titles.get(page.id),title:label,body:panel.textContent});
      button.onclick = () => {
        select(i);
        history.replaceState(null,'','#'+panel.id);
      };
    });
    function select(index) {
      panels.forEach((panel,i) => {
        panel.hidden = i !== index;
        buttons[i].setAttribute('aria-pressed',String(i === index));
      });
      hint.textContent = panels[index].dataset.topic === 'focus'
        ? 'Select a focus point in the photo.' : 'Drag the divider or select a setting.';
    }
    function followTopic() {
      const index = panels.findIndex(panel => '#'+panel.id === location.hash);
      if (index >= 0 || location.hash === '#'+page.id) select(Math.max(0,index));
    }
    select(0);
    followTopic();
    window.addEventListener('hashchange',followTopic);
  }

  const fields = [
    ['Aperture priority','Choose the aperture and ISO. The camera meters the scene and sets the shutter time.','manual-exposure'],
    ['Shutter time','The sensor collects light for about 1/20 s. Use a shorter time to reduce motion trails.','manual-exposure/shutter'],
    ['Aperture','The lens is set to f/2.8. A lower f-number admits more light and narrows the depth of field.','manual-exposure/aperture'],
    ['ISO','ISO 100 sets the readout gain. Raising ISO can brighten a short exposure without collecting more photons.','manual-exposure/iso'],
    ['Focal length','At this camera position, a longer focal length gives a tighter view. Move closer and zoom out to change the background perspective.','manual-framing'],
    ['Auto exposure lock','The open padlock means automatic exposure can update. Lock the reference before changing the framing.','manual-focus/lock'],
    ['Continuous focus','AF-C tracks a placed subject. Set a distance or focus once at a point to switch to MF.','manual-focus'],
    ['Multi metering','The meter evaluates the frame. Choose spot metering to use a specific point instead.','manual-focus/meter']
  ];
  const strip = [...document.querySelectorAll('.read-strip button')];
  const key = document.querySelector('.read-key');
  strip.forEach((btn,i) => {
    const [title,detail,ref] = fields[i];
    btn.setAttribute('aria-label',btn.textContent+' · '+title);
    btn.onclick = () => {
      strip.forEach(other => other.setAttribute('aria-pressed',String(other === btn)));
      key.querySelector('small').textContent = btn.textContent;
      key.querySelector('h2').textContent = title;
      key.querySelector('p').textContent = detail;
      const more = key.querySelector('a');
      more.href = '#'+ref;
      more.textContent = titles.get(ref.split('/')[0])+' →';
    };
  });
  strip[0].click();

  // The static table and reference chapters share the same SDK snapshot.
  const table = byId('action-list');
  const filter = byId('action-find');
  const tabs = [...document.querySelectorAll('#api .segments button')];
  const normalize = text => text.toLowerCase().replace(/[._-]/g,' ');
  const rows = [...table.querySelectorAll('tr[id]')];
  for (const row of rows) {
    const action = row.querySelector('th a');
    const page = byId(action.hash.slice(1));
    const media = page.querySelector('.ref-pair, .rig-demo');
    if (media) {
      media.id = page.id + '/visual';
      const example = link(media.id);
      example.className = 'visual-link';
      example.title = 'View example';
      example.setAttribute('aria-label','View example for '+action.textContent);
      example.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="2" y="4" width="20" height="16" rx="3"/><circle cx="8" cy="9" r="1.5"/><path d="m3 17 5-4 3 2 5-6 6 7"/></svg>';
      action.after(example);
    }
    const text = [...row.cells].map(cell => cell.textContent).join(' ');
    row.dataset.search = normalize(row.parentElement.rows[0].textContent+' '+text);
    chapters.push({id:row.id,book:'Action space',title:action.textContent,body:text});
  }
  function filterActions() {
    // A sticky filter may be several screens below the start of the table.
    const bar = filter.closest('.action-tools');
    const top = bar.getBoundingClientRect().bottom;
    const offset = table.getBoundingClientRect().top - top;
    if (top && !table.hidden && offset < -1) window.scrollBy({top:offset,behavior:'instant'});
    const group = tabs.find(tab => tab.getAttribute('aria-pressed') === 'true').textContent;
    const words = normalize(filter.value).trim().split(/\s+/);
    let count = 0;
    for (const body of table.tBodies) {
      const matches = group === 'All' || group === body.dataset.domain;
      let visible = 0;
      for (const row of body.querySelectorAll('tr[id]')) {
        row.hidden = !matches || !words.every(word => row.dataset.search.includes(word));
        if (!row.hidden) visible++;
      }
      body.hidden = !visible;
      count += visible;
    }
    byId('action-count').textContent = count+' of '+rows.length+' actions';
    table.hidden = count === 0;
    byId('no-actions').hidden = count > 0;
  }
  for (const tab of tabs) {
    tab.onclick = () => {
      for (const other of tabs) other.setAttribute('aria-pressed',String(tab === other));
      filterActions();
    };
  }
  function clearFilters() {
    filter.value = '';
    tabs[0].click();
  }
  filter.oninput = filterActions;
  byId('no-actions').querySelector('button').onclick = () => {clearFilters(); filter.focus();};
  filterActions();
  // Restore a filtered-out permalink before the site router scrolls to it.
  window.addEventListener('hashchange',() => {
    if (location.hash.startsWith('#api/') && byId(location.hash.slice(1))?.hidden) clearFilters();
  });

  // Read types, defaults and constraints straight from each parameter's definition.
  const hint = element('div','action-hint');
  hint.id = 'action-hint';
  hint.hidden = true;
  hint.setAttribute('role','tooltip');
  document.body.append(hint);
  let owner;
  function dismissHint() {
    owner?.removeAttribute('aria-describedby');
    owner = null;
    hint.hidden = true;
  }
  function showHint(a) {
    const spec = byId(a.hash.slice(1))?.closest('[data-key]');
    if (!spec) return;
    dismissHint();
    owner = a;
    hint.replaceChildren(element('b','',a.textContent));
    for (const detail of spec.querySelectorAll('dt small:not([id])')) {
      hint.append(element('small','',detail.textContent));
    }
    hint.append(element('div','',spec.querySelector('dd').textContent));
    a.setAttribute('aria-describedby',hint.id);
    hint.hidden = false;
    const rect = a.getBoundingClientRect();
    const x = Math.min(innerWidth - hint.offsetWidth - 12,rect.left);
    const y = rect.bottom + 8 + hint.offsetHeight < innerHeight
      ? rect.bottom + 8 : rect.top - hint.offsetHeight - 8;
    hint.style.left = Math.max(12,x)+'px';
    hint.style.top = Math.max(8,y)+'px';
  }
  for (const a of table.querySelectorAll('td a')) {
    a.onpointerenter = e => {if (e.pointerType === 'mouse') showHint(a);};
    a.onfocus = () => {if (a.matches(':focus-visible')) showHint(a);};
    a.onpointerleave = a.onblur = () => {if (owner === a) dismissHint();};
  }
  document.addEventListener('keydown',e => {if (e.key === 'Escape') dismissHint();});
  for (const event of ['scroll','resize','hashchange']) window.addEventListener(event,dismissHint);
})();
