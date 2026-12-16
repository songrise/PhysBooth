// Register independent chapters so each page and parameter has a shareable URL.
(() => {
  const guides = [
    ['Camera Manual', ['manual','manual-exposure','manual-focus','manual-flash']],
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
  const lookups = {
    manual: ['ref-equipment/camera-profiles','Camera profiles'],
    'manual-exposure': ['ref-equipment/camera-settings','ISO and shutter options'],
    'manual-focus': ['api/camera_meter_spot','Spot metering parameters'],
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
      chapters.push({id,book,title,body:section.textContent + (id === 'api' ? ' API reference' : '')});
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
    input.oninput = () => {
      showMatches();
      if (input.value && !entries.childElementCount) {
        loadCatalog().then(() => {
          if (document.activeElement === input) showMatches();
        });
      }
    };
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
      for (const [name,items] of options) {
        const group = document.createElement('details');
        group.open = name === book || (isRef && !extraChapters.has(name));
        group.append(element('summary','',name));
        for (const chapter of items) {
          const a = link(chapter,titles.get(chapter));
          if (extraChapters.has(name)) a.textContent = a.textContent.replaceAll('_', '_\u200b');
          if (id === chapter) a.setAttribute('aria-current','page');
          group.append(a);
        }
        sidebar.append(group);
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
        group.label = name;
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


  const fields = [
    ['Aperture priority','Choose the aperture and ISO. The camera meters the scene and sets the shutter time.','manual-exposure'],
    ['Shutter time','The sensor collects light for 0.24 seconds. Use a shorter time to reduce motion trails.','manual-exposure'],
    ['Aperture','The lens is set to f/5.4. A lower f-number admits more light and narrows the depth of field.','manual-exposure'],
    ['ISO','ISO 100 sets the readout gain. Raising ISO can brighten a short exposure without collecting more photons.','manual-exposure'],
    ['Focal length','At this camera position, a longer focal length gives a tighter view. A pair of values indicates a zoom during exposure.','manual-flash'],
    ['Auto exposure lock','The open padlock means automatic exposure can update. Lock the reference before changing the framing.','manual-focus'],
    ['Continuous focus','AF-C tracks a placed subject. Set a distance or focus once at a point to switch to MF.','manual-focus'],
    ['Multi metering','The meter evaluates the frame. Choose spot metering to use a specific point instead.','manual-focus']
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
      more.textContent = titles.get(ref)+' →';
    };
  });
  strip[0].click();

  // Load actions on the first search or visit to the action catalog.
  const filter = byId('action-find');
  const entries = byId('action-list');
  let request;
  function loadCatalog() {
    if (!request) request = populateCatalog();
    return request;
  }
  async function populateCatalog() {
    try {
      const response = await fetch('actions.json');
      if (!response.ok) throw Error('Action catalog unavailable');
      const schemas = await response.json();
      const comparisons = new Map();
      for (const pair of document.querySelectorAll('.sdk-ref .ref-pair, .sdk-ref .rig-demo')) {
        const page = pair.closest('section');
        comparisons.set(page.querySelector('h1').textContent, page.id);
      }
      for (const [name,spec] of Object.entries(schemas)) {
        const panel = document.createElement('details');
        panel.id = 'api/' + name;
        chapters.push({id:panel.id, book:'Action catalog', title:name, body:Object.keys(spec.properties).join(' ')});
        const summary = document.createElement('summary');
        summary.textContent = name;
        panel.append(summary);
        for (const [field,rule] of Object.entries(spec.properties)) {
          const row = document.createElement('div');
          const parameter = document.createElement('code');
          parameter.textContent = field;
          const type = rule.type === 'array' ? 'array[' + rule.minItems + ']' : rule.type;
          row.append(parameter, type+' · '+(spec.required.includes(field) ? 'required' : 'optional'));
          panel.append(row);
        }
        if (!panel.querySelector('div')) panel.append('No parameters');
        const page = byId(comparisons.get(name));
        const requirement = page?.querySelector('.rig-requirement');
        if (requirement) panel.append(requirement.cloneNode(true));
        if (comparisons.has(name)) panel.append(link(comparisons.get(name),'View example →'));
        entries.append(panel);
      }
      filter.disabled = false;
      filter.oninput = () => {
        const q = filter.value.trim().toLowerCase();
        let count = 0;
        for (const panel of entries.children) {
          panel.hidden = !panel.textContent.toLowerCase().includes(q);
          if (!panel.hidden) count++;
        }
        byId('action-count').textContent = count+' of '+entries.childElementCount+' actions';
      };
      filter.oninput();
    } catch {
      byId('action-count').textContent = 'Could not load the catalog. Reopen this chapter to retry.';
      request = null;
    }
  }
  async function reference() {
    const [section, action] = location.hash.slice(1).split('/');
    if (section !== 'api') return;
    await loadCatalog();
    const panel = action && byId('api/' + action);
    if (!panel || location.hash !== '#' + panel.id) return;
    filter.value = '';
    filter.oninput();
    panel.open = true;
    requestAnimationFrame(() => panel.scrollIntoView({behavior:'instant'}));
  }
  window.addEventListener('hashchange',reference);
  reference();
})();

