(() => {
  const form = document.querySelector('[data-estimate-form]');
  const panel = form?.querySelector('[data-finishing-panel]');
  if (!panel) return;
  const parse = id => JSON.parse(document.getElementById(id)?.textContent || 'null');
  const rules = parse('finishing-rules-data') || {}, products = parse('finishing-materials-data') || [];
  const estimateState = parse('estimate-state-data');
  const fieldset = panel.querySelector('fieldset'), walls = panel.querySelector('[data-finishing-walls]');
  const detailsInput = form.querySelector('[name="finish-details"]');
  const input = name => form.querySelector(`[name="finish-${name}"]`);
  const cache = {};
  try { cache[parse('finishing-kind-data')] = JSON.parse(detailsInput.value || '{}') || {}; } catch {}
  let lastKind = '';
  const number = value => Number(String(value ?? '').trim().replace(',', '.'));
  const positive = value => String(value ?? '').trim() !== '' && Number.isFinite(number(value)) && number(value) > 0;
  const round = value => Math.round((value + Number.EPSILON) * 1000) / 1000;
  const fmt = value => new Intl.NumberFormat('es-CO', {maximumFractionDigits: 3, useGrouping: false}).format(value);
  // Material quantities show two decimals (three for m, m² and m³), without rounding.
  const quantityText = (value, unit) => fmt(['m', 'm²', 'm³', 'm2', 'm3'].includes(String(unit).trim().toLowerCase())
    ? value : Math.trunc(Math.round(value * 1000) / 10) / 100);
  // Saved numbers fill their boxes without surplus zeros: 5.000 is shown as 5.
  const trimmed = value => /^-?\d+\.\d*$/.test(String(value)) ? String(value).replace(/0+$/, '').replace(/\.$/, '') : value;
  const element = (tag, className, text) => {
    const node = document.createElement(tag); if (className) node.className = className;
    if (text !== undefined) node.textContent = text; return node;
  };
  const notify = () => form.dispatchEvent(new Event('input', {bubbles: true}));
  function control(parent, label, key, value = '', numeric = true) {
    const wrapper = element('label', 'finishing-input', label);
    const node = element('input'); node.type = numeric ? 'number' : 'text';
    node.dataset.control = key; node.value = numeric ? trimmed(value ?? '') : value ?? ''; node.required = true;
    if (numeric) { node.min = '0.0001'; node.step = '0.0001'; } else node.maxLength = 140;
    const hints = {name: 'Escribe un nombre para reconocer esta zona o tramo.',
      width: key === 'width' && label.includes('tramo') ? 'Indica el ancho que no llevará zócalo, en metros.' : 'Ingresa esta medida en metros.',
      height: 'Ingresa la altura de esta zona, en metros.',
      length: 'Indica el recorrido del zócalo, en metros.'};
    wrapper.append(node, element('small', 'field-description', hints[key] || 'Completa este dato del trabajo.'));
    parent.append(wrapper); return node;
  }
  function addRow(list, row = {}, opening = false, plaster = false) {
    if (list.children.length >= 100) return;
    const wrapper = element('div', 'finishing-zone'); wrapper.dataset.zone = '';
    control(wrapper, opening ? 'Nombre del tramo' : 'Nombre de la zona', 'name', row.name, false);
    control(wrapper, plaster ? 'Largo (m)' : 'Ancho (m)', 'width', row.width);
    if (!opening) control(wrapper, 'Alto (m)', 'height', row.height);
    const remove = element('button', 'text-link danger', 'Eliminar'); remove.type = 'button';
    remove.addEventListener('click', () => { wrapper.remove(); notify(); }); wrapper.append(remove); list.append(wrapper);
  }
  function buildWall(surface, kind, data, completed) {
    const card = element('div', 'finishing-wall'); card.dataset.finishingWall = String(surface.id);
    card.append(element('h3', '', surface.name));
    if (kind === 'scraping' || kind === 'plaster') {
      const label = element('label', 'finishing-input', kind === 'plaster' ? '¿Qué parte vas a pañetar?' : '¿Qué parte vas a raspar?');
      const scope = element('select'); scope.dataset.scope = '';
      scope.add(new Option('Pared completa', 'full')); scope.add(new Option('Zonas parciales', 'partial'));
      scope.value = data.scope || 'full'; label.append(scope); card.append(label);
      card.append(element('p', 'inline-hint', 'En zonas parciales registra áreas que no se superpongan. Se comparan con el área neta de la pared.'));
      const partial = element('div'); partial.dataset.partial = '';
      const list = element('div'); list.dataset.zoneList = ''; partial.append(list);
      (data.zones || []).forEach(row => addRow(list, row, false, kind === 'plaster'));
      const add = element('button', 'button button-secondary button-small', kind === 'plaster' ? 'Agregar área parcial' : 'Agregar zona a raspar'); add.type = 'button';
      add.addEventListener('click', () => { addRow(list, {}, false, kind === 'plaster'); notify(); }); partial.append(add); card.append(partial);
    } else if (kind === 'baseboard') {
      const length = control(card, 'Longitud de esta pared (m)', 'length', completed ? data.length : surface.wall_length || data.length);
      length.readOnly = Boolean(surface.wall_length);
      card.append(element('p', 'inline-hint', surface.wall_length ? 'Se usa la longitud guardada de la pared.' : 'Esta medición no tiene longitud guardada. Indica el recorrido del zócalo.'));
      const list = element('div'); list.dataset.zoneList = ''; card.append(list);
      (data.openings || []).forEach(row => addRow(list, row, true));
      const add = element('button', 'button button-secondary button-small', 'Agregar tramo sin zócalo'); add.type = 'button';
      add.addEventListener('click', () => { addRow(list, {}, true); notify(); }); card.append(add);
    }
    return card;
  }
  function readWall(card, kind) {
    const values = [...card.querySelectorAll('[data-zone]')].map(row => Object.fromEntries(
      [...row.querySelectorAll('[data-control]')].map(node => [node.dataset.control, node.value])));
    return ['scraping', 'plaster'].includes(kind) ? {scope: card.querySelector('[data-scope]').value, zones: values}
      : {length: card.querySelector('[data-control="length"]').value, openings: values};
  }
  function preciseRatio(numerator, denominator) {
    const gcd = (a, b) => { while (b) [a, b] = [b, a % b]; return a; };
    const divisor = gcd(numerator, denominator);
    const n = numerator / divisor, d = denominator / divisor;
    let rest = d, twos = 0, fives = 0;
    while (rest % 2n === 0n) { rest /= 2n; twos++; }
    while (rest % 5n === 0n) { rest /= 5n; fives++; }
    if (rest !== 1n) return decimalRatio([n, d], 3);
    const places = Math.max(twos, fives);
    if (!places) return String(n);
    const scaled = n * 2n ** BigInt(places - twos) * 5n ** BigInt(places - fives);
    const digits = String(scaled).padStart(places + 1, '0');
    return `${digits.slice(0, -places)},${digits.slice(-places).replace(/0+$/, '')}`;
  }
  // Calculate with exact fractions; only the shown text is shortened, without rounding.
  function amount(quantity, mode, rate, coats, packageSize, presentations = []) {
    const q = BigInt(Math.round(quantity * 1000)), r = BigInt(Math.round(rate * 10000));
    const n = mode === 'coverage' ? q * BigInt(coats) * 10000n : q * BigInt(coats) * r;
    const d = mode === 'coverage' ? 1000n * r : 10000000n;
    const toThree = (a, b) => Number((a * 2000n + b) / (2n * b)) / 1000;
    const base = toThree(n, d), total = toThree(n * 105n, d * 100n);
    const size = packageSize ? BigInt(Math.round(packageSize * 10000)) : null;
    const packages = size ? decimalRatio([n * 105n * 10000n, d * 100n * size]) : null;
    const equivalents = presentations.map(item => ({label: item.label,
      value: decimalRatio([n * 105n * 1000n, d * 100n * BigInt(item.liters_thousandths)])}));
    return {base, waste: round(total - base), total, packages, equivalents};
  }
  function appendPaintEquivalents(parent, equivalents) {
    if (!equivalents.length) return;
    const block = element('div', 'paint-equivalents'); block.dataset.paintEquivalents = '';
    block.append(element('small', '', 'Equivalencias de pintura · 5 % incluido'));
    equivalents.forEach(item => block.append(element('small', '', `${item.value} ${item.label}`)));
    parent.append(block);
  }
  const rational = value => {
    const match = String(value).replace(',', '.').match(/^(\d*)(?:\.(\d*))?(?:e([+-]?\d+))?$/i);
    const decimals = match[2] || '', exponent = Number(match[3] || 0) - decimals.length;
    const numerator = BigInt((match[1] || '0') + decimals);
    return exponent >= 0 ? [numerator * 10n ** BigInt(exponent), 1n] : [numerator, 10n ** BigInt(-exponent)];
  };
  const multiply = (a, b) => [a[0] * b[0], a[1] * b[1]];
  const add = (a, b) => [a[0] * b[1] + b[0] * a[1], a[1] * b[1]];
  const ratioText = value => preciseRatio(...value);
  const decimalRatio = (value, places = 2) => {
    const digits = String(value[0] * 10n ** BigInt(places) / value[1]).padStart(places + 1, '0');
    const decimals = digits.slice(-places).replace(/0+$/, '');
    return digits.slice(0, -places) + (decimals ? `,${decimals}` : '');
  };
  function plasterAmount(area, thickness, yieldValue, dosage, liters) {
    const base = multiply(area, rational(thickness));
    const waste = multiply(base, [5n, 100n]), total = add(base, waste);
    const yieldRatio = rational(yieldValue), sacks = multiply(total, [yieldRatio[1], yieldRatio[0]]);
    const cans = multiply(sacks, [dosage === '1:3' ? 3n : 4n, 1n]);
    const buckets = multiply(cans, [2n, 1n]);
    const sand = multiply(multiply(buckets, rational(liters)), [1n, 1000n]);
    return {area: decimalRatio(area), base: decimalRatio(base), waste: decimalRatio(waste), total: decimalRatio(total),
      baseSacks: decimalRatio(multiply(base, [yieldRatio[1], yieldRatio[0]])),
      sacks: decimalRatio(sacks), cans: decimalRatio(cans), buckets: decimalRatio(buckets), sand: decimalRatio(sand)};
  }
  function plasterBlock(parent, result) {
    const values = [['Cemento con desperdicio (5 %)', result.sacks, 'bultos'],
      ['Arena en latas (5 % incluido)', result.cans, 'latas']];
    values.forEach(([label, value, unit]) => {
      const line = element('div', 'preview-line');
      line.append(element('span', '', label), element('strong', '', `${value} ${unit}`)); parent.append(line);
    });
  }
  window.wallFinishing = {
    update({selected, activity, kind, saved, completed}) {
      const rule = rules[kind]; panel.hidden = !rule;
      if (!rule) { fieldset.disabled = true; return null; }
      fieldset.disabled = Boolean(completed);
      panel.querySelector('[data-finishing-title]').textContent = activity.name;
      panel.querySelector('.finishing-rule').hidden = kind === 'plaster';
      panel.querySelector('[data-finishing-formula]').textContent = kind === 'plaster' ? '' : rule.formula;
      panel.querySelector('[data-finishing-note]').textContent = kind === 'plaster' ? '' : rule.note;
      panel.querySelector('[data-finishing-additional]').hidden = ['vinyl', 'drywall'].includes(kind);
      const visibleFields = ['vinyl', 'drywall'].includes(kind) ? ['material'] : kind === 'scraping' ? [] : kind === 'plaster' ? ['material', 'thickness', 'dosage', 'bucket_liters', 'yield_per_sack'] : kind === 'baseboard' ? ['material', 'package_size', 'variant']
        : ['material', 'coats', 'rate', ...(['mortar', 'stucco'].includes(kind) ? ['package_size'] : [])];
      panel.querySelectorAll('[data-finish-group]').forEach(group => {
        const name = group.dataset.finishGroup, shown = visibleFields.includes(name);
        group.hidden = !shown; input(name).disabled = !shown || Boolean(completed) || name === 'dosage';
        input(name).required = shown && name !== 'variant';
        if (rule[`${name === 'package_size' ? 'package' : name}_label`])
          group.querySelector('label').textContent = rule[`${name === 'package_size' ? 'package' : name}_label`] + ' *';
        if (name === 'material') group.querySelector('label').textContent = 'Producto *';
      });
      const hasProduct = kind !== 'scraping';
      const keepHistorical = Boolean(hasProduct && estimateState?.preserve_material && estimateState.kind === kind);
      const automaticProduct = hasProduct ? products.find(p => keepHistorical
        ? p.id === estimateState.material_id
        : p.id === activity.material_id && (kind === 'plaster' || p.unit === rule.unit)) : null;
      const material = input('material');
      const signature = `${rule.unit || ''}|${activity.id}|${automaticProduct?.id || ''}`;
      if (material.dataset.unit !== signature) {
        material.replaceChildren(new Option('Selecciona el producto', ''));
        const choices = automaticProduct ? [automaticProduct] : [];
        choices.forEach(p => material.add(new Option(`${p.name} (${p.unit})`, String(p.id))));
        material.value = String(automaticProduct?.id || '');
        material.dataset.unit = signature;
      }
      panel.querySelector('[data-manual-product]').hidden = true;
      panel.querySelector('[data-automatic-product-group]').hidden = !hasProduct;
      panel.querySelector('[data-automatic-product]').value = automaticProduct
        ? kind === 'plaster' ? 'Cemento y arena (bultos y latas)' : `${automaticProduct.name} (${automaticProduct.unit})` : hasProduct ? 'Producto no configurado' : '';
      panel.querySelector('[data-automatic-product-note]').textContent = keepHistorical
        ? 'Producto del registro anterior. Su historial de consumo se conserva.'
        : 'Asignado automáticamente según la actividad.';
      material.disabled = true; material.required = false;
      if (lastKind && lastKind !== kind) {
        cache[lastKind] ||= {};
        walls.querySelectorAll('[data-finishing-wall]').forEach(card => { cache[lastKind][card.dataset.finishingWall] = readWall(card, lastKind); });
        walls.replaceChildren();
      }
      lastKind = kind; cache[kind] ||= {};
      const needsWallDetails = ['scraping', 'baseboard', 'plaster'].includes(kind);
      walls.hidden = !needsWallDetails;
      walls.querySelectorAll('[data-finishing-wall]').forEach(card => {
        if (!selected.some(s => String(s.id) === card.dataset.finishingWall)) {
          cache[kind][card.dataset.finishingWall] = readWall(card, kind); card.remove();
        }
      });
      const details = {}, rows = []; let valid = Boolean(selected.length), gross = 0;
      selected.forEach(surface => {
        let q = Number(surface.quantity), data = {}, card;
        if (needsWallDetails) {
          card = walls.querySelector(`[data-finishing-wall="${surface.id}"]`);
          if (!card) { card = buildWall(surface, kind, cache[kind][surface.id] || {}, completed); walls.append(card); }
          data = readWall(card, kind); details[surface.id] = data; cache[kind][surface.id] = data;
        }
        if (kind === 'scraping' || kind === 'plaster') {
          const partial = data.scope === 'partial'; card.querySelector('[data-partial]').hidden = !partial;
          card.querySelectorAll('[data-zone] input').forEach(node => { node.disabled = !partial || Boolean(completed); node.required = partial; });
          if (partial) {
            q = data.zones.reduce((sum, z) => sum + number(z.width) * number(z.height), 0);
            q = kind === 'plaster' ? Number(q.toFixed(8)) : round(q);
            valid &&= data.zones.length > 0 && data.zones.every(z => z.name.trim() && positive(z.width) && positive(z.height) &&
              (!surface.width || number(z.width) <= number(surface.width)) && (!surface.height || number(z.height) <= number(surface.height))) && q <= Number(surface.quantity);
          }
        }
        if (kind === 'baseboard') {
          const length = number(data.length); gross += length;
          q = round(length - data.openings.reduce((sum, opening) => sum + number(opening.width), 0));
          valid &&= positive(data.length) && data.openings.every(o => o.name.trim() && positive(o.width)) && q > 0;
        }
        if (saved) { q = Number(saved.quantity); valid = true; }
        valid &&= q > 0 && Number.isFinite(q); rows.push({id: surface.id, name: surface.name, quantity: q,
          exactArea: kind === 'plaster' && data.scope === 'partial' && !saved && data.zones.every(z => positive(z.width) && positive(z.height))
            ? data.zones.reduce((sum, z) => add(sum, multiply(rational(z.width), rational(z.height))), [0n, 1n])
            : Number.isFinite(q) && q >= 0 ? rational(q.toFixed(8)) : [0n, 1n]});
      });
      detailsInput.value = JSON.stringify(details);
      const workValid = valid;
      if (kind === 'drywall') {
        valid &&= Boolean(material.value);
        const results = panel.querySelector('[data-finishing-results]'); results.replaceChildren();
        const quantity = rows.reduce((sum, row) => sum + row.quantity, 0);
        let totalText = '';
        if (valid) {
          const parameters = estimateState?.drywall_parameters || rule;
          const sheetArea = multiply(rational(parameters.sheet_width), rational(parameters.sheet_length));
          const area = rows.reduce((sum, row) => add(sum, row.exactArea), [0n, 1n]);
          totalText = `${decimalRatio(multiply(area, [sheetArea[1], sheetArea[0]]))} láminas`;
          const block = element('div', 'finishing-result');
          block.append(element('h3', '', 'Láminas de drywall estimadas'));
          for (const [label, value] of [['Área neta del cielo raso', `${ratioText(area)} m²`],
            ['Área por lámina', `${ratioText(sheetArea)} m²`], ['Cantidad de láminas', totalText]]) {
            const line = element('div', 'preview-line');
            line.append(element('span', '', label), element('strong', '', value)); block.append(line);
          }
          results.append(block);
        }
        return {valid: Boolean(valid), workValid: Boolean(workValid), quantity, unit: 'm²', rows, gross,
          total: 0, totalText, materialUnit: rule.unit};
      }
      if (kind === 'vinyl') {
        valid &&= Boolean(material.value);
        const results = panel.querySelector('[data-finishing-results]'); results.replaceChildren();
        const quantity = round(rows.reduce((sum, row) => sum + row.quantity, 0));
        if (valid) {
          const block = element('div', 'finishing-result');
          block.append(element('h3', '', rows[0].name));
          const line = element('div', 'preview-line');
          line.append(element('span', '', 'Piso vinílico estimado'), element('strong', '', `${quantityText(quantity, 'm²')} m²`));
          block.append(line); results.append(block);
        }
        return {valid: Boolean(valid), workValid: Boolean(workValid), quantity, unit: 'm²', rows, gross,
          total: quantity, totalText: `${fmt(quantity)} m²`, materialUnit: 'm²'};
      }
      if (kind === 'plaster') {
        const dosage = input('dosage').value, thickness = input('thickness').value;
        const yieldValue = input('yield_per_sack').value;
        const liters = input('bucket_liters').value;
        const configured = positive(yieldValue) && positive(liters);
        valid &&= positive(thickness) && number(thickness) <= 9999.9999 && configured && number(yieldValue) <= 999999.999999 && number(liters) <= 999999.9999
          && Boolean(material.value) && ['1:3', '1:4'].includes(dosage);
        const results = panel.querySelector('[data-finishing-results]'); results.replaceChildren();
        let totalText = '—';
        if (valid) {
          const combinedArea = rows.reduce((sum, row) => add(sum, row.exactArea), [0n, 1n]);
          const result = plasterAmount(combinedArea, thickness, yieldValue, dosage, liters);
          const summary = element('div', 'finishing-result plaster-result');
          summary.append(element('h3', '', rows[0].name)); plasterBlock(summary, result); results.append(summary);
          totalText = `${result.sacks} bultos · ${result.cans} latas`;
        }
        return {valid: Boolean(valid), workValid: Boolean(workValid), quantity: Number(rows.reduce((sum, row) => sum + row.quantity, 0).toFixed(8)),
          unit: 'm²', rows, gross, total: 0, totalText, materialUnit: ''};
      }
      const coats = kind === 'baseboard' || kind === 'scraping' ? 1 : number(input('coats').value);
      const rate = kind === 'baseboard' || kind === 'scraping' ? 1 : number(input('rate').value);
      const packageSize = ['mortar', 'stucco', 'baseboard'].includes(kind) ? number(input('package_size').value) : null;
      valid &&= rate > 0 && rate <= 99999999.9999 && Number.isFinite(rate) && Number.isInteger(coats) && coats >= 1 && coats <= 10000;
      valid &&= !['mortar', 'stucco', 'baseboard'].includes(kind) || packageSize > 0 && packageSize <= 99999999.9999 && Number.isFinite(packageSize);
      valid &&= kind === 'scraping' || Boolean(material.value);
      const results = panel.querySelector('[data-finishing-results]'); results.replaceChildren();
      let total = 0;
      const quantity = round(rows.reduce((sum, row) => sum + row.quantity, 0));
      if (valid) {
        rows.forEach(row => {
          const result = amount(row.quantity, rule.mode || 'consumption', rate, coats, packageSize, rule.presentations);
          row.result = result; total += result.total;
          const block = element('div', 'finishing-result'); block.append(element('h3', '', row.name));
          for (const [label, value] of [['Cantidad base', result.base], ['Adicional 5 %', result.waste], ['Total con adicional', result.total]]) {
            const line = element('div', 'preview-line'); line.append(element('span', '', label), element('strong', '', `${quantityText(value, rule.unit)} ${rule.unit}`)); block.append(line);
          }
          if (result.packages !== null) block.append(element('p', 'purchase-result', `Cantidad calculada: ${result.packages} ${rule.package_name}.`));
          appendPaintEquivalents(block, result.equivalents);
          results.append(block);
        });
        const combined = amount(quantity, rule.mode || 'consumption', rate, coats, packageSize, rule.presentations);
        const summary = element('div', 'finishing-result finishing-total');
        summary.append(element('h3', '', 'Total de la selección'), element('p', '', `${quantityText(round(total), rule.unit)} ${rule.unit} con el 5 % incluido.`));
        if (combined.packages !== null) summary.append(element('strong', '', `Equivalencia total: ${combined.packages} ${rule.package_name}. Se suman las paredes sin redondear las unidades.`));
        appendPaintEquivalents(summary, combined.equivalents);
        results.append(summary);
      } else results.append(element('p', 'inline-hint', 'Completa los datos válidos de esta actividad para ver el cálculo.'));
      return {valid: Boolean(valid), workValid: Boolean(workValid), quantity, unit: kind === 'baseboard' ? 'm' : 'm²', rows, gross, total: round(total), materialUnit: rule.unit};
    }
  };
})();
