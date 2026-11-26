from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError

from .finishing import RULES, work_quantity
from .models import Estimate, EstimateMaterial, Material
from .widgets import NumberInput


class FinishingForm(forms.Form):
    material = forms.ModelChoiceField(label='Producto', queryset=Material.objects.none(), required=False)
    coats = forms.IntegerField(label='Capas', min_value=1, max_value=10000, initial=1, required=False)
    rate = forms.DecimalField(label='Consumo o rendimiento', min_value=Decimal('0.0001'), max_digits=12,
        decimal_places=4, required=False, widget=NumberInput(attrs={'step': '0.0001'}))
    package_size = forms.DecimalField(label='Contenido por presentación', min_value=Decimal('0.0001'),
        max_digits=12, decimal_places=4, required=False, widget=NumberInput(attrs={'step': '0.0001'}))
    variant = forms.CharField(label='Tipo o referencia del zócalo (opcional)', max_length=140, required=False)
    details = forms.JSONField(required=False, widget=forms.HiddenInput)
    thickness = forms.DecimalField(label='Espesor del pañete (m)', min_value=Decimal('0.0001'),
        max_digits=8, decimal_places=4, required=False, widget=NumberInput(attrs={'step': '0.0001'}))
    dosage = forms.ChoiceField(label='Dosificación', choices=[
        ('1:4', '1:4 — 4 latas u 8 baldes por bulto')], initial='1:4', required=False,
        disabled=True, widget=forms.HiddenInput)
    bucket_liters = forms.DecimalField(label='Litros por balde (L)', min_value=Decimal('0.0001'),
        max_digits=10, decimal_places=4, required=False,
        help_text='Ingresa la capacidad del balde indicada por el ingeniero.',
        widget=NumberInput(attrs={'step': '0.0001'}))
    yield_per_sack = forms.DecimalField(label='Rendimiento R (m³ por bulto)', min_value=Decimal('0.000001'),
        max_digits=12, decimal_places=6, required=False,
        help_text='Ingresa el volumen de mortero que rinde un bulto, indicado por el ingeniero.',
        widget=NumberInput(attrs={'step': '0.000001'}))

    def __init__(self, *args, kind='generic', surfaces=(), estimate=None, activity=None, **kwargs):
        self.kind, self.surfaces, self.estimate = kind, list(surfaces), estimate
        self.line = estimate.materials.order_by('pk').first() if estimate else None
        initial = dict(kwargs.pop('initial', {}) or {})
        if estimate:
            initial.update(details={str(estimate.surface_id): estimate.calculation_parameters},
                           variant=estimate.calculation_parameters.get('variant', ''),
                           thickness=estimate.calculation_parameters.get('thickness'),
                           dosage=estimate.calculation_parameters.get('dosage', '1:4'),
                           yield_per_sack=estimate.calculation_parameters.get('yield_per_sack'),
                           bucket_liters=estimate.calculation_parameters.get('bucket_liters'))
        if self.line:
            initial.update(material=self.line.material_id, coats=self.line.coats, rate=self.line.rate,
                           package_size=self.line.package_size)
        super().__init__(*args, initial=initial, **kwargs)
        rule = RULES.get(kind, {})
        self.activity = estimate.activity if estimate else activity
        if kind == 'plaster' and estimate and estimate.calculation_parameters.get('dosage') == '1:3':
            self.fields['dosage'].choices = [('1:3', '1:3 — dosificación del registro anterior')]
        self.dosage_label = dict(self.fields['dosage'].choices).get(self.initial.get('dosage', '1:4'), '')
        self.fields['material'].queryset = Material.available_for_estimates()
        for name in ('material', 'coats', 'rate', 'package_size', 'variant'):
            self.fields[name].widget.attrs['data-finishing-input'] = name
        if rule.get('unit') and kind != 'scraping':
            self.fields['material'].queryset = Material.available_for_estimates().filter(unit=rule['unit'])
        self.preserve_material = bool(kind in RULES and kind != 'scraping' and self.line and (
            estimate.status == Estimate.COMPLETED or self.line.consumptions.exists() or self.line.plaster_consumptions.exists()))
        self.automatic_material = None
        if kind in RULES and kind != 'scraping':
            activity = estimate.activity if estimate else activity
            self.automatic_material = (self.line.material if self.preserve_material else
                Material.available_for_estimates().filter(pk=activity.material_id).first() if kind == 'plaster' and activity else
                Material.available_for_estimates().filter(pk=activity.material_id, unit=rule['unit']).first() if activity else None)
            field = self.fields['material']
            field.disabled = True
            field.queryset = Material.objects.filter(pk=self.automatic_material.pk) if self.automatic_material else Material.objects.none()
            field.error_messages['required'] = 'El producto correspondiente a esta actividad no está configurado. Solicita su revisión.'
            self.initial['material'] = self.automatic_material.pk if self.automatic_material else None
        for name in ('material', 'coats', 'rate', 'package_size'):
            self.fields[name].required = (name == 'material' and kind not in ('generic', 'scraping') or
                name in ('coats', 'rate') and kind in ('mortar', 'stucco', 'painting') or
                name == 'package_size' and kind in ('mortar', 'stucco', 'baseboard'))
        for name, label in (('coats', 'coats_label'), ('rate', 'rate_label'), ('package_size', 'package_label')):
            if rule.get(label): self.fields[name].label = rule[label]
        for name in ('thickness', 'dosage', 'bucket_liters', 'yield_per_sack'):
            self.fields[name].required = kind == 'plaster'
        if estimate and estimate.status == Estimate.COMPLETED:
            for field in self.fields.values(): field.disabled = True

    def clean(self):
        data = super().clean()
        if self.kind not in RULES:
            raise ValidationError('La actividad no tiene una fórmula de acabados válida.')
        if self.estimate and self.estimate.status == Estimate.COMPLETED:
            return data
        engineering = {}
        if self.kind == 'plaster':
            dosage = data.get('dosage')
            if not dosage or not data.get('thickness') or not data.get('bucket_liters') or not data.get('yield_per_sack'):
                return data
            yield_value = data['yield_per_sack']
            liters = data['bucket_liters']
            engineering = {'dosage': dosage, 'thickness': str(data['thickness']),
                'yield_per_sack': format(yield_value, '.6f'), 'bucket_liters': format(liters, '.4f')}
        details = data.get('details')
        if details is None: details = {}
        if not isinstance(details, dict) or len(details) > 100:
            raise ValidationError('Las medidas de las paredes no son válidas.')
        selected_ids = {str(surface.pk) for surface in self.surfaces}
        if set(details) - selected_ids:
            raise ValidationError('Hay medidas que no pertenecen a las superficies seleccionadas.')
        self.results = []
        for surface in self.surfaces:
            raw = details.get(str(surface.pk), {})
            if not isinstance(raw, dict):
                raise ValidationError('Las medidas específicas de la pared no son válidas.')
            params = {'formula_version': 1}
            if self.kind == 'drywall':
                # Dimensions belong to the formula, never to editable POST data.
                saved = self.estimate.calculation_parameters if self.estimate else RULES['drywall']
                params.update({key: saved.get(key, RULES['drywall'][key])
                    for key in ('sheet_width', 'sheet_length')})
            if self.kind in ('scraping', 'plaster'):
                scope = raw.get('scope', 'full')
                if scope not in ('full', 'partial'):
                    raise ValidationError('Selecciona pared completa o zonas parciales.')
                params.update(scope=scope, zones=raw.get('zones', []) if scope == 'partial' else [])
                if self.kind == 'plaster':
                    params.update(engineering)
            if self.kind == 'baseboard':
                params.update(length=raw.get('length'), openings=raw.get('openings', []), variant=data.get('variant', ''))
            try:
                quantity = work_quantity(self.kind, surface, params)
            except ValidationError as exc:
                raise ValidationError(f'{surface.name}: {"; ".join(exc.messages)}')
            self.results.append((surface.pk, quantity, params))
        if self.line and data.get('material') and self.line.material_id != data['material'].pk and self.line.consumptions.exists():
            self.add_error('material', 'Este producto tiene consumos registrados. Conserva el producto o crea otra estimación.')
        return data

    def save(self, estimates):
        if self.estimate and self.estimate.status == Estimate.COMPLETED:
            return
        quantities = {pk: (q, params) for pk, q, params in self.results}
        for estimate in estimates:
            quantity, params = quantities[estimate.surface_id]
            estimate.calculation_kind = self.kind
            estimate.calculation_parameters = params
            estimate.quantity_unit = 'm' if self.kind == 'baseboard' else 'm²'
            estimate.quantity_snapshot = quantity
            estimate.direct_quantity = None  # The snapshot supports larger quantities than the legacy field.
            estimate.follows_space = not (self.kind in ('scraping', 'plaster') and params.get('scope') == 'partial')
            estimate.save()
            if self.kind == 'scraping':
                continue
            rule = RULES[self.kind]
            line = self.line if self.estimate else None
            line = line or EstimateMaterial(estimate=estimate)
            line.material = self.cleaned_data['material']
            line.rate_mode = rule['mode']
            line.rate = (Decimal('1') if self.kind in ('vinyl', 'drywall') else self.cleaned_data['thickness'] if self.kind == 'plaster' else
                self.cleaned_data.get('rate') if self.kind != 'baseboard' else Decimal('1'))
            line.coats = self.cleaned_data.get('coats') if self.kind not in ('baseboard', 'plaster', 'vinyl', 'drywall') else 1
            line.waste_percent = Decimal('0') if self.kind in ('vinyl', 'drywall') else Decimal('5')
            line.package_size = (self.cleaned_data.get('package_size')
                if self.kind in ('mortar', 'stucco', 'baseboard') else None)
            line.package_label = rule.get('package_name', '')
            line.save()
