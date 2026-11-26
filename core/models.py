from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction

from django.core.validators import MinValueValidator
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Sum

from .services import calculate_material, calculate_quantity, calculate_floor_area, summarize_surface_measurements
from .finishing import KINDS, RULES, material_breakdown, paint_equivalents, work_quantity, plaster_breakdown, fraction_decimal, drywall_breakdown
from .finishing import decimal_quantity, quantity_places


ZERO = Decimal('0')
SELECTABLE_SURFACE_TYPES = [('wall', 'Pared'), ('floor', 'Piso'), ('ceiling', 'Cielo raso')]
# Keep the legacy type available internally for existing records and activities.
SURFACE_TYPES = SELECTABLE_SURFACE_TYPES + [('other', 'Otro elemento')]


def validate_surface_types(value):
    if not isinstance(value, list) or not value or any(item not in dict(SURFACE_TYPES) for item in value):
        raise ValidationError('Selecciona al menos un tipo de superficie válido.')


class Project(models.Model):
    name = models.CharField('nombre', max_length=140)
    location = models.CharField('ubicación', max_length=160, blank=True)
    description = models.TextField('descripción', blank=True)
    created_at = models.DateTimeField('creado', auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'obra'
        verbose_name_plural = 'obras'

    def __str__(self):
        return self.name


class Space(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='spaces', verbose_name='obra')
    name = models.CharField('nombre del espacio', max_length=140)
    level = models.CharField('bloque o nivel', max_length=100, blank=True)
    notes = models.TextField('notas', blank=True)

    class Meta:
        ordering = ['project__name', 'name']
        unique_together = [('project', 'name')]
        verbose_name = 'espacio'
        verbose_name_plural = 'espacios'

    def __str__(self):
        return f'{self.project.name} · {self.name}'

    @property
    def measurement_totals(self):
        return summarize_surface_measurements(self.surfaces.all())

    @property
    def pending_surface_count(self):
        return sum(1 for surface in self.surfaces.all() if surface.needs_measurement_review)


class Surface(models.Model):
    SELECTABLE_METHODS = [
        ('surface', 'Pared o superficie rectangular'),
        ('area', 'Piso o superficie horizontal (largo × ancho)'),
        ('length', 'Longitud'), ('manual', 'Cantidad medida directamente'),
    ]
    # Preserve the meaning and calculations of measurements already saved.
    METHODS = SELECTABLE_METHODS + [
        ('volume', 'Volumen rectangular'), ('units', 'Conteo de unidades'),
        ('walls', 'Paredes de una habitación rectangular'),
    ]
    space = models.ForeignKey(Space, on_delete=models.CASCADE, related_name='surfaces', verbose_name='espacio')
    name = models.CharField('nombre de la superficie o elemento', max_length=140)
    surface_type = models.CharField('tipo de superficie', max_length=12, choices=SURFACE_TYPES, default='other')
    measurement_method = models.CharField('¿Qué vas a medir?', max_length=12, choices=METHODS, default='surface')
    quantity_unit = models.CharField('unidad de medida', max_length=24, default='m²')
    direct_quantity = models.DecimalField('cantidad medida', max_digits=15, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(Decimal('0.001'))])
    needs_measurement_review = models.BooleanField(default=False)
    length = models.DecimalField('largo (m)', max_digits=10, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(ZERO)])
    width = models.DecimalField('ancho (m)', max_digits=10, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(ZERO)])
    height = models.DecimalField('alto (m)', max_digits=10, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(ZERO)])
    floor_layout = models.CharField('Forma del piso', max_length=6, default='single',
        choices=[('single', 'Un rectángulo'), ('two', 'Dos rectángulos')])
    length_second = models.DecimalField('Largo de la parte 2 (m)', max_digits=10, decimal_places=3,
        null=True, blank=True, validators=[MinValueValidator(ZERO)])
    width_second = models.DecimalField('Ancho de la parte 2 (m)', max_digits=10, decimal_places=3,
        null=True, blank=True, validators=[MinValueValidator(ZERO)])
    notes = models.TextField('notas', blank=True)

    class Meta:
        ordering = ['space__name', 'id']
        unique_together = [('space', 'name')]
        verbose_name = 'superficie o elemento'
        verbose_name_plural = 'superficies y elementos'

    def __str__(self):
        return f'{self.space.name} · {self.name}'

    @property
    def gross_quantity(self):
        if self.needs_measurement_review:
            return None
        if self.floor_layout == 'two':
            return calculate_floor_area(self.length, self.width, self.length_second, self.width_second)
        return calculate_quantity(self.measurement_method, self.length, self.width,
            self.height, direct_quantity=self.direct_quantity)

    @property
    def deducted_quantity(self):
        return sum((item.area for item in self.deductions.all()), ZERO)

    @property
    def net_quantity(self):
        return None if self.needs_measurement_review else self.gross_quantity - self.deducted_quantity

    @property
    def floor_parts(self):
        if self.surface_type != 'floor' or self.measurement_method != 'area' or not self.length or not self.width:
            return []
        parts = [{'length': str(self.length), 'width': str(self.width)}]
        if self.floor_layout == 'two':
            parts.append({'length': str(self.length_second), 'width': str(self.width_second)})
        return parts

    def clean(self):
        super().clean()
        if self.floor_layout == 'two':
            if self.surface_type != 'floor' or self.measurement_method != 'area':
                raise ValidationError('La división en dos rectángulos corresponde a un piso medido por área.')
            for name in ('length', 'width', 'length_second', 'width_second'):
                value = getattr(self, name)
                if value is None or value <= 0:
                    raise ValidationError({name: 'Ingresa un valor mayor que cero.'})


class SurfaceDeduction(models.Model):
    surface = models.ForeignKey(Surface, on_delete=models.CASCADE, related_name='deductions')
    name = models.CharField('nombre del área a descontar', max_length=140)
    width = models.DecimalField('ancho (m)', max_digits=10, decimal_places=3, validators=[MinValueValidator(Decimal('0.001'))])
    height = models.DecimalField('alto (m)', max_digits=10, decimal_places=3, validators=[MinValueValidator(Decimal('0.001'))])

    class Meta:
        ordering = ['id']
        verbose_name = 'área a descontar'
        verbose_name_plural = 'áreas a descontar'

    @property
    def area(self):
        return (self.width * self.height).quantize(Decimal('0.001'), rounding=ROUND_HALF_UP)

    def __str__(self):
        return self.name


class Activity(models.Model):
    WALLS = 'walls'
    AREA = 'area'
    LENGTH = 'length'
    VOLUME = 'volume'
    UNITS = 'units'
    MANUAL = 'manual'
    METHODS = [
        (WALLS, 'Paredes de un espacio'),
        (AREA, 'Área rectangular'),
        (LENGTH, 'Longitud'),
        (VOLUME, 'Volumen rectangular'),
        (UNITS, 'Conteo de unidades'),
        (MANUAL, 'Cantidad medida manualmente'),
    ]
    name = models.CharField('nombre de la actividad', max_length=140, unique=True)
    allowed_surface_types = models.JSONField('superficies compatibles', default=list, validators=[validate_surface_types])
    method = models.CharField('forma de medir', max_length=12, choices=METHODS)
    quantity_unit = models.CharField('unidad de obra', max_length=24, default='m²', help_text='Para medición manual puedes escribir cualquier unidad, por ejemplo m², kg o jornada.')
    description = models.CharField('descripción', max_length=240, blank=True)
    material = models.ForeignKey('Material', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='activities', verbose_name='material asignado',
        help_text='Material único que se asignará automáticamente. Raspado no utiliza material.')
    plaster_yield_13 = models.DecimalField('R mezcla 1:3 (m³/bulto)', max_digits=12, decimal_places=6,
        null=True, blank=True, validators=[MinValueValidator(Decimal('0.000001'))])
    plaster_yield_14 = models.DecimalField('R mezcla 1:4 (m³/bulto)', max_digits=12, decimal_places=6,
        null=True, blank=True, validators=[MinValueValidator(Decimal('0.000001'))])
    plaster_bucket_liters = models.DecimalField('capacidad del balde (L)', max_digits=10, decimal_places=4,
        null=True, blank=True, validators=[MinValueValidator(Decimal('0.0001'))])

    calculation_kind = models.CharField('fórmula de la actividad', max_length=16, choices=KINDS, default='generic')

    class Meta:
        ordering = ['name']
        verbose_name = 'actividad'
        verbose_name_plural = 'actividades'

    def __str__(self):
        return self.name

    def supports_surface(self, surface):
        if self.calculation_kind == 'drywall':
            return surface.surface_type == 'ceiling' and 'ceiling' in self.allowed_surface_types and surface.quantity_unit == 'm²'
        if self.calculation_kind == 'vinyl':
            return surface.surface_type == 'floor' and 'floor' in self.allowed_surface_types and surface.quantity_unit == 'm²'
        if self.calculation_kind != 'generic':
            return surface.surface_type == 'wall' and surface.surface_type in self.allowed_surface_types and (
                surface.quantity_unit == 'm²' or self.calculation_kind == 'baseboard' and surface.quantity_unit == 'm')
        return surface.surface_type in self.allowed_surface_types and self.quantity_unit == surface.quantity_unit


class Material(models.Model):
    name = models.CharField('nombre del material', max_length=140, unique=True)
    unit = models.CharField('unidad del material', max_length=24, help_text='Ejemplo: L, kg, caja, saco o und.')
    notes = models.CharField('notas', max_length=240, blank=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'material'
        verbose_name_plural = 'materiales'

    def __str__(self):
        return f'{self.name} ({self.unit})'

    @classmethod
    def available_for_estimates(cls):
        # Keep the legacy record for its history, but stop offering it for new selections.
        return cls.objects.exclude(name__iexact='Mortero')


class Estimate(models.Model):
    PLANNED = 'planned'
    IN_PROGRESS = 'in_progress'
    COMPLETED = 'completed'
    STATUSES = [(PLANNED, 'Planeada'), (IN_PROGRESS, 'En ejecución'), (COMPLETED, 'Terminada')]

    space = models.ForeignKey(Space, on_delete=models.CASCADE, related_name='estimates', verbose_name='espacio')
    surface = models.ForeignKey(Surface, on_delete=models.CASCADE, related_name='estimates', verbose_name='superficie')
    activity = models.ForeignKey(Activity, on_delete=models.PROTECT, related_name='estimates', verbose_name='actividad')
    method = models.CharField('forma de medir', max_length=12, choices=Activity.METHODS)
    quantity_unit = models.CharField('unidad de obra', max_length=24)
    quantity_snapshot = models.DecimalField('cantidad de obra guardada', max_digits=29, decimal_places=8, null=True, blank=True)
    follows_space = models.BooleanField('usar la medición del espacio', default=True)
    length = models.DecimalField('largo (m)', max_digits=10, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(ZERO)])
    width = models.DecimalField('ancho (m)', max_digits=10, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(ZERO)])
    height = models.DecimalField('alto (m)', max_digits=10, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(ZERO)])
    deductions = models.DecimalField('área a descontar (m²)', max_digits=10, decimal_places=3, default=ZERO, validators=[MinValueValidator(ZERO)])
    repetitions = models.PositiveIntegerField('espacios o superficies iguales', default=1)
    direct_quantity = models.DecimalField('cantidad medida', max_digits=12, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(ZERO)])
    notes = models.TextField('notas', blank=True)
    status = models.CharField('estado', max_length=12, choices=STATUSES, default=PLANNED)
    created_at = models.DateTimeField('creada', auto_now_add=True)
    calculation_kind = models.CharField('fórmula guardada', max_length=16, choices=KINDS, default='generic')
    calculation_parameters = models.JSONField('medidas específicas de la actividad', default=dict, blank=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'estimación'
        verbose_name_plural = 'estimaciones'

    def __str__(self):
        return f'{self.activity.name} · {self.space.name} · {self.surface.name}'

    @property
    def measured_quantity(self):
        if self.quantity_snapshot is not None:
            return self.quantity_snapshot
        return calculate_quantity(self.method, self.length, self.width, self.height,
                                  self.deductions, self.repetitions, self.direct_quantity)

    @property
    def is_finishing(self):
        return self.calculation_kind != 'generic'

    @property
    def finishing_rule(self):
        return RULES.get(self.calculation_kind, {})

    @property
    def work_breakdown(self):
        return material_breakdown(self.measured_quantity, 'consumption', Decimal('1'))

    def quantity_for_surface(self, surface, net):
        return work_quantity(self.calculation_kind, surface, dict(self.calculation_parameters), net)


class EstimateMaterial(models.Model):
    COVERAGE = 'coverage'
    CONSUMPTION = 'consumption'
    RATE_MODES = [(COVERAGE, 'Rendimiento: obra por unidad de material'),
                  (CONSUMPTION, 'Consumo: material por unidad de obra')]

    estimate = models.ForeignKey(Estimate, on_delete=models.CASCADE, related_name='materials', verbose_name='estimación')
    material = models.ForeignKey(Material, on_delete=models.PROTECT, related_name='estimate_lines', verbose_name='material')
    rate_mode = models.CharField('tipo de rendimiento', max_length=12, choices=RATE_MODES, default=COVERAGE)
    rate = models.DecimalField('valor del rendimiento', max_digits=12, decimal_places=4, validators=[MinValueValidator(Decimal('0.0001'))])
    coats = models.PositiveIntegerField('capas o aplicaciones', default=1)
    waste_percent = models.DecimalField('adicional (%)', max_digits=5, decimal_places=2, default=ZERO, validators=[MinValueValidator(ZERO)])
    package_size = models.DecimalField('contenido por presentación', max_digits=12, decimal_places=4, null=True, blank=True,
        validators=[MinValueValidator(Decimal('0.0001'))])
    package_label = models.CharField('unidad de compra', max_length=24, blank=True)

    class Meta:
        ordering = ['id']
        unique_together = [('estimate', 'material')]
        verbose_name = 'material estimado'
        verbose_name_plural = 'materiales estimados'

    def __str__(self):
        return f'{self.material.name} · {self.estimate}'

    @property
    def estimated_quantity(self):
        if self.is_plaster:
            return fraction_decimal(self.breakdown['total'])
        if self.estimate.is_finishing:
            return self.breakdown['total']
        return calculate_material(self.estimate.measured_quantity, self.rate_mode,
                                  self.rate, self.coats, self.waste_percent)

    @property
    def breakdown(self):
        if self.is_drywall:
            return drywall_breakdown(self.estimate.measured_quantity, self.estimate.calculation_parameters)
        if self.is_plaster:
            return plaster_breakdown(self.estimate.measured_quantity, self.estimate.calculation_parameters)
        return material_breakdown(self.estimate.measured_quantity, self.rate_mode, self.rate, self.coats,
            Decimal('0') if self.estimate.calculation_kind == 'vinyl' else
            Decimal('5') if self.estimate.is_finishing else self.waste_percent, self.package_size)

    @property
    def is_plaster(self):
        return self.estimate.calculation_kind == 'plaster'

    @property
    def is_drywall(self):
        return self.estimate.calculation_kind == 'drywall'

    @property
    def unit(self):
        return 'm³' if self.is_plaster else self.material.unit

    @property
    def plaster_result(self):
        return self.breakdown if self.is_plaster else None

    @property
    def package_display_label(self):
        """Show mortar sacks consistently, including previously saved estimates."""
        if self.estimate.calculation_kind == 'mortar':
            return RULES['mortar']['package_name']
        return self.package_label

    @property
    def paint_equivalents(self):
        if self.estimate.calculation_kind == 'painting' and self.material.unit == 'L':
            return paint_equivalents(self.breakdown['exact_total'])
        return None

    @property
    def actual_quantity(self):
        if hasattr(self, '_prefetched_objects_cache') and 'consumptions' in self._prefetched_objects_cache:
            return sum((entry.quantity for entry in self.consumptions.all()), ZERO)
        return self.consumptions.aggregate(total=Sum('quantity'))['total'] or ZERO

    @property
    def difference(self):
        if self.is_drywall:
            return Fraction(self.actual_quantity) - self.estimated_quantity
        return self.actual_quantity - self.estimated_quantity

    @property
    def comparison_rows(self):
        """Keep plaster ingredients and their actual uses in their own units."""
        if not self.is_plaster:
            return [{'name': self.material.name, 'unit': self.unit, 'estimated': self.estimated_quantity,
                'actual': self.actual_quantity, 'difference': self.difference, 'is_plaster': False,
                'exact_quantity': self.is_drywall}]
        result = self.plaster_result
        entries = list(self.plaster_consumptions.all())
        rows = []
        for component, name, unit, key, base in (
            ('cement', 'Cemento', 'bultos', 'sacks', result['base_sacks']),
            ('sand', 'Arena', 'latas', 'cans', result['base_sacks'] * (3 if result['dosage'] == '1:3' else 4)),
        ):
            actual = sum((Fraction(getattr(entry, component)) for entry in entries), Fraction(0))
            estimated = result[key]
            rows.append({'component': component, 'name': name, 'unit': unit, 'estimated': estimated,
                'base': base, 'waste': estimated - base, 'actual': actual,
                'difference': actual - estimated, 'is_plaster': True})
        return rows


class Consumption(models.Model):
    line = models.ForeignKey(EstimateMaterial, on_delete=models.CASCADE, related_name='consumptions', verbose_name='material estimado')
    quantity = models.DecimalField('cantidad utilizada', max_digits=24, decimal_places=10, validators=[MinValueValidator(Decimal('0.0000000001'))])
    date = models.DateField('fecha')
    notes = models.CharField('observación', max_length=240, blank=True)

    class Meta:
        ordering = ['-date', '-id']
        verbose_name = 'consumo'
        verbose_name_plural = 'consumos'

    def __str__(self):
        quantity = decimal_quantity(self.quantity, quantity_places(self.line.unit))
        return f'{quantity} {self.line.unit} · {self.line.material.name} · {self.date}'


class PlasterConsumption(models.Model):
    line = models.ForeignKey(EstimateMaterial, on_delete=models.CASCADE, related_name='plaster_consumptions',
        verbose_name='estimación de pañete')
    cement = models.DecimalField('Cemento utilizado (bultos)', max_digits=24, decimal_places=10,
        validators=[MinValueValidator(ZERO)])
    sand = models.DecimalField('Arena utilizada (latas)', max_digits=24, decimal_places=10,
        validators=[MinValueValidator(ZERO)])
    date = models.DateField('fecha')
    notes = models.CharField('observación', max_length=240, blank=True)

    class Meta:
        ordering = ['-date', '-id']
        verbose_name = 'consumo de pañete'
        verbose_name_plural = 'consumos de pañete'
        constraints = [models.CheckConstraint(
            condition=models.Q(cement__gte=0, sand__gte=0) & (models.Q(cement__gt=0) | models.Q(sand__gt=0)),
            name='plaster_consumption_positive_material')]

    def clean(self):
        super().clean()
        if self.line_id and not self.line.is_plaster:
            raise ValidationError('Este registro solo corresponde a una estimación de pañete.')
        if self.cement is not None and self.sand is not None and self.cement == 0 and self.sand == 0:
            raise ValidationError('Registra una cantidad mayor que cero en al menos uno de los materiales.')

    def __str__(self):
        return f'{decimal_quantity(self.cement, 2)} bultos · {decimal_quantity(self.sand, 2)} latas · {self.date}'
