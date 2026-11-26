from datetime import date
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError

from .models import Activity, Consumption, PlasterConsumption, Estimate, EstimateMaterial, Material, Project, Space, Surface, SurfaceDeduction, SURFACE_TYPES, SELECTABLE_SURFACE_TYPES
from .services import calculate_quantity, calculate_floor_area
from .finishing import RULES
from .widgets import NumberInput


class ProjectForm(forms.ModelForm):
    class Meta:
        model = Project
        fields = ['name', 'location', 'description']
        widgets = {'description': forms.Textarea(attrs={'rows': 3})}


class SpaceForm(forms.ModelForm):
    class Meta:
        model = Space
        fields = ['name', 'level', 'notes']
        widgets = {'notes': forms.Textarea(attrs={'rows': 3})}


class SurfaceForm(forms.ModelForm):
    confirm_recalculation = forms.BooleanField(
        required=False, label='Confirmo que se recalculen las estimaciones en curso de esta superficie.')

    class Meta:
        model = Surface
        fields = ['name', 'surface_type', 'measurement_method', 'floor_layout', 'length', 'width', 'height', 'length_second', 'width_second',
                  'direct_quantity', 'quantity_unit', 'notes']
        widgets = {
            'length': NumberInput(attrs={'min': '0', 'step': '0.001'}),
            'width': NumberInput(attrs={'min': '0', 'step': '0.001'}),
            'height': NumberInput(attrs={'min': '0', 'step': '0.001'}),
            'length_second': NumberInput(attrs={'min': '0.001', 'step': '0.001'}),
            'width_second': NumberInput(attrs={'min': '0.001', 'step': '0.001'}),
            'notes': forms.Textarea(attrs={'rows': 2}),
            'direct_quantity': NumberInput(attrs={'min': '0.001', 'step': '0.001'}),
            'quantity_unit': forms.TextInput(attrs={'placeholder': 'Escribe la unidad, por ejemplo m² o kg'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['quantity_unit'].required = False
        self.fields['floor_layout'].required = False
        self.fields['measurement_method'].choices = Surface.SELECTABLE_METHODS
        if self.instance.pk and self.instance.measurement_method not in dict(Surface.SELECTABLE_METHODS):
            self.fields['measurement_method'].choices = [('', 'Selecciona cómo vas a medir')] + Surface.SELECTABLE_METHODS
            self.fields['measurement_method'].help_text = 'Esta superficie usa una medición anterior. Selecciona una de las opciones disponibles para actualizar sus medidas.'
            if not self.is_bound:
                self.initial['measurement_method'] = ''
        self.fields['surface_type'].choices = [('', 'Selecciona el tipo de superficie')] + SELECTABLE_SURFACE_TYPES
        if not self.is_bound and (not self.instance.pk or self.instance.surface_type not in dict(SELECTABLE_SURFACE_TYPES)):
            self.initial['surface_type'] = ''
        if self.instance.pk and self.instance.surface_type not in dict(SELECTABLE_SURFACE_TYPES):
            self.fields['surface_type'].help_text = 'Selecciona Pared, Piso o Cielo raso para actualizar el tipo de esta superficie.'
        for name in ('length', 'width', 'height', 'length_second', 'width_second', 'direct_quantity', 'quantity_unit'):
            self.fields[name].widget.attrs['data-measurement-field'] = name

    def clean(self):
        data = super().clean()
        method = data.get('measurement_method')
        floor_area = data.get('surface_type') == 'floor' and method == 'area'
        layout = data.get('floor_layout') or 'single'
        if layout == 'two' and not floor_area:
            self.add_error('floor_layout', 'Selecciona Piso y la medición de piso por largo y ancho para usar dos rectángulos.')
        data['floor_layout'] = layout if floor_area else 'single'
        required = {
            'surface': ('width', 'height'), 'area': ('length', 'width'),
            'walls': ('length', 'width', 'height'), 'length': ('length',),
            'volume': ('length', 'width', 'height'), 'units': ('direct_quantity',),
            'manual': ('direct_quantity',),
        }
        if floor_area and layout == 'two':
            required['area'] += ('length_second', 'width_second')
        for name in required.get(method, ()):
            if data.get(name) is None or data[name] <= 0:
                self.add_error(name, 'Ingresa un valor mayor que cero.')
        unit = {'surface': 'm²', 'area': 'm²', 'walls': 'm²', 'length': 'm', 'volume': 'm³', 'units': 'und'}.get(method)
        if unit:
            data['quantity_unit'] = unit
        elif not data.get('quantity_unit', '').strip():
            self.add_error('quantity_unit', 'Escribe la unidad de la cantidad medida.')
        else:
            data['quantity_unit'] = data['quantity_unit'].strip()
        # Discard dimensions that do not belong to the selected measurement.
        for name in ('length', 'width', 'height', 'length_second', 'width_second', 'direct_quantity'):
            if name not in required.get(method, ()):
                data[name] = None
        if not self.errors and method:
            try:
                self.gross_quantity = (calculate_floor_area(data.get('length'), data.get('width'),
                    data.get('length_second'), data.get('width_second')) if floor_area and layout == 'two' else
                    calculate_quantity(method, data.get('length'), data.get('width'),
                        data.get('height'), direct_quantity=data.get('direct_quantity')))
            except ValidationError as exc:
                self.add_error(None, exc)
        return data


class SurfaceDeductionForm(forms.ModelForm):
    class Meta:
        model = SurfaceDeduction
        fields = ['name', 'width', 'height']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'Escribe un nombre', 'data-deduction-name': ''}),
            'width': NumberInput(attrs={'min': '0.001', 'step': '0.001', 'data-deduction-width': ''}),
            'height': NumberInput(attrs={'min': '0.001', 'step': '0.001', 'data-deduction-height': ''}),
        }


class BaseSurfaceDeductionFormSet(forms.BaseInlineFormSet):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for form in self.forms:
            # An edited row must belong to this space, including forged POSTs.
            form.fields['id'].queryset = SurfaceDeduction.objects.filter(surface=self.instance) if self.instance.pk else SurfaceDeduction.objects.none()


SurfaceDeductionFormSet = forms.inlineformset_factory(
    Surface, SurfaceDeduction, form=SurfaceDeductionForm, extra=0, can_delete=True,
    formset=BaseSurfaceDeductionFormSet, max_num=100, validate_max=True, absolute_max=200)


class ActivityForm(forms.ModelForm):
    allowed_surface_types = forms.MultipleChoiceField(label='Superficies compatibles', choices=SURFACE_TYPES,
        widget=forms.CheckboxSelectMultiple, help_text='Solo se ofrecerá esta actividad para estos tipos y su misma unidad de obra.')

    class Meta:
        model = Activity
        fields = ['name', 'quantity_unit', 'allowed_surface_types', 'material', 'description',
            'plaster_yield_13', 'plaster_yield_14', 'plaster_bucket_liters']
        widgets = {'quantity_unit': forms.TextInput(attrs={'list': 'unit-suggestions', 'placeholder': 'Ej. m², m, m³, und'}),
            'plaster_yield_13': NumberInput, 'plaster_yield_14': NumberInput, 'plaster_bucket_liters': NumberInput}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['material'].queryset = Material.available_for_estimates()
        self.fields['material'].required = self.instance.calculation_kind != 'scraping'

    def clean(self):
        data = super().clean()
        material = data.get('material')
        kind = self.instance.calculation_kind
        if kind == 'scraping' and material:
            self.add_error('material', 'Raspado no utiliza material.')
        elif material and kind in RULES and kind != 'plaster' and material.unit != RULES[kind]['unit']:
            self.add_error('material', f"El material debe estar expresado en {RULES[kind]['unit']}.")
        if data.get('quantity_unit'):
            data['quantity_unit'] = data['quantity_unit'].strip()
        if self.instance.pk and self.instance.estimates.exists():
            if data.get('quantity_unit') != self.instance.quantity_unit:
                self.add_error('quantity_unit', 'Esta actividad ya tiene estimaciones. No cambies su unidad.')
        return data

    def save(self, commit=True):
        obj = super().save(commit=False)
        if not obj.pk:
            obj.method = 'manual'
        if commit:
            obj.save()
        return obj


class MaterialForm(forms.ModelForm):
    class Meta:
        model = Material
        fields = ['name', 'unit', 'notes']

    def clean_unit(self):
        unit = self.cleaned_data['unit'].strip()
        if self.instance.pk and self.instance.estimate_lines.exists() and unit != self.instance.unit:
            raise ValidationError('Este material ya tiene registros. Crea otro material para usar una unidad diferente.')
        return unit


class EstimateForm(forms.Form):
    space = forms.ModelChoiceField(label='Espacio', queryset=Space.objects.all())
    surfaces = forms.ModelMultipleChoiceField(label='Superficie a estimar', queryset=Surface.objects.all(), widget=forms.CheckboxSelectMultiple)
    activity = forms.ModelChoiceField(label='Actividad', queryset=Activity.objects.all())
    notes = forms.CharField(label='Notas', required=False, widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, *args, instance=None, **kwargs):
        self.instance = instance
        super().__init__(*args, **kwargs)
        self.fields['surfaces'].queryset = Surface.objects.select_related('space').prefetch_related('deductions')
        if not instance:
            self.fields['surfaces'].queryset = self.fields['surfaces'].queryset.exclude(surface_type='floor')
        if instance:
            self.initial.update(space=instance.space_id, surfaces=[instance.surface_id], activity=instance.activity_id, notes=instance.notes)
            if instance.status == Estimate.COMPLETED:
                self.fields['space'].disabled = True
                self.fields['surfaces'].disabled = True
            if instance.is_finishing:
                self.fields['activity'].disabled = True
            if instance.materials.exists():
                self.fields['activity'].disabled = True
        if self.is_bound:
            key = self.add_prefix('surfaces')
            selected_ids = self.data.getlist(key) if hasattr(self.data, 'getlist') else self.data.get(key, [])
            if not isinstance(selected_ids, (list, tuple)):
                selected_ids = [selected_ids]
        else:
            selected_ids = self.initial.get('surfaces', [])
        selected = list(self.fields['surfaces'].queryset.filter(pk__in=[value for value in selected_ids if str(value).isdigit()]))
        if selected:
            activities = Activity.objects.all() if instance else Activity.objects.exclude(calculation_kind='vinyl')
            compatible_ids = [activity.pk for activity in activities
                if all(activity.supports_surface(surface) for surface in selected) and
                (not instance or instance.is_finishing or activity.calculation_kind == 'generic' or activity.pk == instance.activity_id)]
            if instance and (instance.status == Estimate.COMPLETED or instance.is_finishing):
                compatible_ids.append(instance.activity_id)
            self.fields['activity'].queryset = Activity.objects.filter(pk__in=compatible_ids)
            if not instance and not self.is_bound and len(selected) == 1 and selected[0].surface_type == 'ceiling' and not self.initial.get('activity'):
                automatic = self.fields['activity'].queryset.filter(calculation_kind='drywall').first()
                if automatic:
                    self.initial['activity'] = automatic.pk
        else:
            self.fields['activity'].queryset = Activity.objects.none()
            self.fields['activity'].widget.attrs['disabled'] = True

    def clean_surfaces(self):
        surfaces = self.cleaned_data['surfaces']
        if len(surfaces) != 1:
            raise ValidationError('Selecciona una sola superficie por estimación.')
        return surfaces

    def clean(self):
        data = super().clean()
        space, activity, surfaces = data.get('space'), data.get('activity'), data.get('surfaces')
        if not space or not activity or not surfaces:
            return data
        for surface in surfaces:
            if surface.space_id != space.pk:
                self.add_error('surfaces', 'Todas las superficies deben pertenecer al espacio seleccionado.')
                continue
            if self.instance and self.instance.status == Estimate.COMPLETED:
                if activity.calculation_kind == 'generic' and activity.quantity_unit != self.instance.quantity_unit:
                    self.add_error('activity', 'La unidad debe coincidir con el cálculo guardado.')
                if activity.pk == self.instance.activity_id:
                    continue
            if not activity.supports_surface(surface):
                self.add_error('activity', f'La actividad seleccionada no es compatible con {surface.name} ({surface.get_surface_type_display()}, {surface.quantity_unit}).')
            if surface.needs_measurement_review:
                self.add_error('surfaces', f'Revisa y guarda las medidas de {surface.name} antes de estimar.')
            elif surface.net_quantity is None or surface.net_quantity <= 0:
                self.add_error('surfaces', f'{surface.name} debe tener una cantidad final mayor que cero.')
            elif activity.calculation_kind == 'generic' and activity.quantity_unit != surface.quantity_unit:
                self.add_error('surfaces', f'{surface.name} está en {surface.quantity_unit}. La actividad está en {activity.quantity_unit}. Selecciona superficies con la misma unidad.')
        return data

    def save(self):
        results = []
        for surface in self.cleaned_data['surfaces']:
            obj = self.instance or Estimate()
            obj.space = self.cleaned_data['space']
            obj.surface = surface
            obj.activity = self.cleaned_data['activity']
            obj.notes = self.cleaned_data['notes']
            if obj.status != Estimate.COMPLETED:
                obj.method = 'manual'
                obj.quantity_unit = surface.quantity_unit
                obj.quantity_snapshot = surface.net_quantity
                obj.direct_quantity = obj.quantity_snapshot
                obj.deductions = Decimal('0')
                obj.repetitions = 1
                obj.length = obj.width = obj.height = None
                obj.follows_space = True
            obj.save()
            results.append(obj)
        return results


class EstimateMaterialForm(forms.ModelForm):
    is_material_assignment = True

    def __init__(self, *args, activity=None, estimate=None, **kwargs):
        super().__init__(*args, **kwargs)
        estimate = self.instance.estimate if self.instance.pk else estimate
        activity = estimate.activity if estimate else activity
        self.preserve_material = bool(self.instance.pk and (
            self.instance.material.name.casefold() == 'mortero' or
            estimate.status == Estimate.COMPLETED or self.instance.consumptions.exists() or
            not estimate.is_finishing and activity and activity.calculation_kind == 'vinyl'))
        self.automatic_material = (self.instance.material if self.preserve_material else
            Material.available_for_estimates().filter(pk=activity.material_id).first() if activity else None)
        field = self.fields['material']
        field.disabled = True
        field.widget = forms.HiddenInput()
        field.queryset = Material.objects.filter(pk=self.automatic_material.pk) if self.automatic_material else Material.objects.none()
        field.error_messages['required'] = 'El material de esta actividad no está configurado. Solicita su revisión.'
        self.initial['material'] = self.automatic_material.pk if self.automatic_material else None

    class Meta:
        model = EstimateMaterial
        fields = ['material', 'rate_mode', 'rate', 'coats', 'waste_percent']
        widgets = {
            'rate': NumberInput(attrs={'min': '0.0001', 'step': '0.0001'}),
            'coats': NumberInput(attrs={'min': '1', 'step': '1'}),
            'waste_percent': NumberInput(attrs={'min': '0', 'max': '100', 'step': '0.01'}),
        }

    def clean(self):
        data = super().clean()
        if data.get('coats') is not None and data['coats'] < 1:
            self.add_error('coats', 'Debe ser al menos 1.')
        if data.get('waste_percent') is not None and data['waste_percent'] > 100:
            self.add_error('waste_percent', 'El adicional no puede superar el 100 %.')
        return data


class ConsumptionForm(forms.ModelForm):
    class Meta:
        model = Consumption
        fields = ['quantity', 'date', 'notes']
        widgets = {
            'quantity': NumberInput(attrs={'min': '0.001', 'step': '0.001'}),
            'date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }

    def __init__(self, *args, line=None, **kwargs):
        super().__init__(*args, **kwargs)
        if line and (line.is_plaster or line.is_drywall):
            self.fields['quantity'].widget.attrs.update(min='0.0000000001', step='0.0000000001')
        else:
            self.fields['quantity'].decimal_places = 3
            self.fields['quantity'].min_value = Decimal('0.001')
        self.fields['date'].initial = date.today()
        self.fields['date'].input_formats = ['%Y-%m-%d']


class PlasterConsumptionForm(forms.ModelForm):
    class Meta:
        model = PlasterConsumption
        fields = ['cement', 'sand', 'date', 'notes']
        widgets = {
            'cement': NumberInput(attrs={'min': '0', 'step': '0.0000000001'}),
            'sand': NumberInput(attrs={'min': '0', 'step': '0.0000000001'}),
            'date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }
        help_texts = {
            'cement': 'Puedes ingresar una fracción decimal de bulto. Usa 0 si no utilizaste cemento.',
            'sand': 'Usa 0 si no utilizaste arena en este registro.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['date'].initial = date.today()
        self.fields['date'].input_formats = ['%Y-%m-%d']
