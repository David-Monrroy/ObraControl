(() => {
  const parse = id => {
    try { return JSON.parse(document.getElementById(id)?.textContent || 'null'); }
    catch { return null; }
  };
  const format = value => new Intl.NumberFormat('es-CO', {maximumFractionDigits: 3, useGrouping: false}).format(value);
  const numeric = element => {
    const value = element?.value?.trim().replace(',', '.');
    return value ? Number(value) : NaN;
  };
  const rounded = value => Math.round((value + Number.EPSILON) * 1000) / 1000;
  const setText = (selector, value) => document.querySelectorAll(selector).forEach(element => {element.textContent = value;});

  const spaceForm = document.querySelector('[data-space-form]');
  if (spaceForm) {
    const field = name => spaceForm.elements.namedItem(name);
    const list = spaceForm.querySelector('[data-deduction-list]');
    const methodFields = {
      surface: ['width', 'height'], area: ['length', 'width'],
      walls: ['length', 'width', 'height'], length: ['length'],
      volume: ['length', 'width', 'height'], units: ['direct_quantity'],
      manual: ['direct_quantity', 'quantity_unit']
    };
    const units = {surface: 'm²', area: 'm²', walls: 'm²', length: 'm', volume: 'm³', units: 'und'};
    const formulas = {
      surface: 'Ancho × alto − áreas a descontar.',
      area: 'Largo × ancho − áreas a descontar.',
      walls: '2 × (largo + ancho) × alto − áreas a descontar. Incluye todas las paredes de una habitación rectangular.',
      length: 'Longitud medida en metros.', volume: 'Largo × ancho × alto.',
      units: 'Número de unidades registradas.', manual: 'Cantidad medida directamente en la unidad que indiques.'
    };
    let previousType = field('surface_type').value;
    function updateSpace(event) {
      const type = field('surface_type').value;
      if (event?.target === field('surface_type') && type === 'floor' && previousType !== type)
        field('measurement_method').value = 'area';
      previousType = type;
      const method = field('measurement_method').value;
      const floorArea = type === 'floor' && method === 'area';
      const splitFloor = floorArea && field('floor_layout').value === 'two';
      const visibleFields = [...(methodFields[method] || []), ...(splitFloor ? ['length_second', 'width_second'] : [])];
      spaceForm.querySelector('[data-floor-layout-group]').hidden = !floorArea;
      field('floor_layout').disabled = !floorArea;
      spaceForm.querySelector('[data-floor-second-fields]').hidden = !splitFloor;
      spaceForm.querySelector('[data-floor-first-heading]').hidden = !splitFloor;
      for (const [name, label] of [['width', 'Ancho'], ['length', 'Largo']]) {
        spaceForm.querySelector(`[data-field-group="${name}"] label`).textContent = `${label}${splitFloor ? ' de la parte 1' : ''} (m) *`;
      }
      const areaMethod = ['surface', 'area', 'walls'].includes(method);
      spaceForm.querySelectorAll('[data-field-group]').forEach(group => {
        const visible = visibleFields.includes(group.dataset.fieldGroup);
        group.hidden = !visible;
        group.querySelectorAll('input').forEach(input => {
          input.disabled = !visible;
          input.required = Boolean(visible);
        });
      });
      const unit = units[method] || field('quantity_unit').value.trim();
      if (units[method]) field('quantity_unit').value = unit;
      const length = numeric(field('length')), width = numeric(field('width')), height = numeric(field('height'));
      let gross = method === 'surface' ? width * height : method === 'area' ? length * width
        : method === 'walls' ? 2 * (length + width) * height
        : method === 'length' ? length : method === 'volume' ? length * width * height
        : numeric(field('direct_quantity'));
      if (splitFloor) gross += numeric(field('length_second')) * numeric(field('width_second'));
      const validDimensions = visibleFields.filter(name => name !== 'quantity_unit')
        .every(name => Number.isFinite(numeric(field(name))) && numeric(field(name)) > 0);
      gross = rounded(gross);
      let deducted = 0, validDeductions = true, activeRows = 0;
      list.querySelectorAll('[data-deduction-row]').forEach(row => {
        const deleted = row.querySelector('input[name$="-DELETE"]').checked;
        row.hidden = deleted;
        row.querySelectorAll('[data-deduction-name], [data-deduction-width], [data-deduction-height]').forEach(input => {
          input.required = !deleted;
          input.disabled = deleted;
        });
        if (deleted) return;
        activeRows += 1;
        const w = numeric(row.querySelector('[data-deduction-width]'));
        const h = numeric(row.querySelector('[data-deduction-height]'));
        const valid = Number.isFinite(w) && w > 0 && Number.isFinite(h) && h > 0;
        const area = rounded(w * h);
        row.querySelector('[data-deduction-area]').textContent = valid ? `${format(area)} m²` : '—';
        if (valid) deducted += area;
        else validDeductions = false;
      });
      deducted = rounded(deducted);
      const section = spaceForm.querySelector('[data-deductions-section]');
      section.hidden = !areaMethod && activeRows === 0;
      spaceForm.querySelector('[data-deduction-type-warning]').hidden = areaMethod;
      spaceForm.querySelector('[data-add-deduction]').hidden = !areaMethod;
      spaceForm.querySelector('[data-deduction-empty]').hidden = activeRows > 0;
      const deductionLine = document.querySelector('[data-space-deducted-line]');
      if (deductionLine) deductionLine.hidden = !areaMethod;
      const net = rounded(gross - deducted);
      const valid = validDimensions && Number.isFinite(gross) && gross > 0 && validDeductions && net > 0 && (areaMethod || !activeRows) && unit;
      setText('[data-space-gross], [data-mobile-space-gross]', validDimensions ? `${format(gross)} ${unit}` : '—');
      setText('[data-space-deducted]', validDeductions ? `${format(deducted)} m²` : '—');
      setText('[data-space-net], [data-mobile-space-net]', valid ? `${format(net)} ${unit}` : '—');
      setText('#space-measurement-help', splitFloor ? '(Ancho 1 × largo 1) + (ancho 2 × largo 2) − áreas a descontar.' : formulas[method]);
      setText('[data-floor-part-areas]', splitFloor && validDimensions
        ? `Parte 1: ${format(length * width)} m² · Parte 2: ${format(numeric(field('length_second')) * numeric(field('width_second')))} m².` : '');
      setText('[data-space-formula]', valid ? 'Esta cantidad se utilizará automáticamente en tus estimaciones.'
        : gross > 0 && net <= 0 ? 'Los descuentos deben ser menores que el área total.' : 'Completa las medidas con valores mayores que cero.');
    }
    spaceForm.querySelector('[data-add-deduction]').addEventListener('click', () => {
      const total = field('deductions-TOTAL_FORMS');
      const activeCount = [...list.querySelectorAll('[data-deduction-row]')].filter(row => !row.querySelector('input[name$="-DELETE"]').checked).length;
      if (activeCount >= 100 || Number(total.value) >= 200) return;
      const template = document.getElementById('deduction-empty-form').innerHTML.replaceAll('__prefix__', total.value);
      list.insertAdjacentHTML('beforeend', template);
      total.value = String(Number(total.value) + 1);
      updateSpace();
      list.lastElementChild.querySelector('[data-deduction-name]').focus();
    });
    list.addEventListener('click', event => {
      const button = event.target.closest('[data-remove-deduction]');
      if (!button) return;
      const row = button.closest('[data-deduction-row]');
      row.querySelector('input[name$="-DELETE"]').checked = true;
      updateSpace();
    });
    spaceForm.addEventListener('input', updateSpace);
    spaceForm.addEventListener('change', updateSpace);
    updateSpace();
  }

})();
