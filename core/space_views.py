from decimal import Decimal

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .forms import SpaceForm, SurfaceForm, SurfaceDeductionFormSet
from .models import Estimate, EstimateMaterial, Project, Space, Surface
from .services import summarize_materials
from .finishing import work_quantity
from django.core.exceptions import ValidationError


def space_form(request, project_id=None, pk=None):
    space = get_object_or_404(Space, pk=pk) if pk else None
    project = space.project if space else get_object_or_404(Project, pk=project_id)
    instance = space or Space(project=project)
    form = SpaceForm(request.POST if request.method == 'POST' else None, instance=instance)
    if request.method == 'POST' and form.is_valid():
        duplicate = project.spaces.filter(name__iexact=form.cleaned_data['name'])
        if space:
            duplicate = duplicate.exclude(pk=space.pk)
        if duplicate.exists():
            form.add_error('name', 'Ya existe un espacio con este nombre en la obra.')
        else:
            obj = form.save()
            messages.success(request, 'Espacio guardado. Ahora puedes agregar sus superficies y elementos.')
            return redirect('core:space_detail', pk=obj.pk)
    return render(request, 'core/simple_form.html', {
        'form': form, 'title': 'Editar espacio' if space else 'Nuevo espacio',
        'eyebrow': project.name,
        'description': 'Identifica el lugar de trabajo. Dentro podrás agregar paredes, pisos y otros elementos con nombres libres.',
        'cancel_url': reverse('core:space_detail', args=[space.pk]) if space else reverse('core:project_detail', args=[project.pk]),
        'delete_url': reverse('core:delete', args=['espacio', space.pk]) if space else None,
    })


def space_detail(request, pk):
    space = get_object_or_404(Space.objects.select_related('project').prefetch_related('surfaces__deductions'), pk=pk)
    surfaces = space.surfaces.prefetch_related(
        'deductions', 'estimates__activity', 'estimates__materials__material', 'estimates__materials__consumptions',
        'estimates__materials__plaster_consumptions')
    lines = EstimateMaterial.objects.filter(estimate__space=space).select_related('material', 'estimate').prefetch_related('consumptions', 'plaster_consumptions')
    scraping_rows = [estimate.work_breakdown for estimate in space.estimates.filter(calculation_kind='scraping')]
    scraping = sum((row['base'] for row in scraping_rows), Decimal('0'))
    return render(request, 'core/space_detail.html', {
        'space': space, 'surfaces': surfaces, 'totals': space.measurement_totals,
        'can_estimate': any(surface.surface_type != 'floor' and not surface.needs_measurement_review for surface in surfaces),
        'pending_count': space.pending_surface_count, 'material_totals': summarize_materials(lines),
        'scraping_total': scraping,
        'scraping_extra': sum((row['waste'] for row in scraping_rows), Decimal('0')),
        'scraping_final': sum((row['total'] for row in scraping_rows), Decimal('0')),
    })


def surface_form(request, space_id=None, pk=None):
    surface = get_object_or_404(Surface, pk=pk) if pk else None
    space = surface.space if surface else get_object_or_404(Space, pk=space_id)
    instance = surface or Surface(space=space)
    previous_quantity = surface.net_quantity if surface and not surface.needs_measurement_review else None
    previous_unit = instance.quantity_unit
    active = instance.estimates.filter(follows_space=True).exclude(status=Estimate.COMPLETED) if surface else Estimate.objects.none()
    active_count = active.count()
    completed_count = instance.estimates.filter(status=Estimate.COMPLETED).count() if surface else 0
    form = SurfaceForm(request.POST if request.method == 'POST' else None, instance=instance)
    formset = SurfaceDeductionFormSet(request.POST if request.method == 'POST' else None, instance=instance, prefix='deductions')
    valid = form.is_valid() if request.method == 'POST' else False
    deductions_valid = formset.is_valid() if request.method == 'POST' else False
    if valid and deductions_valid:
        duplicate = space.surfaces.filter(name__iexact=form.cleaned_data['name'])
        if surface:
            duplicate = duplicate.exclude(pk=surface.pk)
        if duplicate.exists():
            form.add_error('name', 'Ya existe una superficie con este nombre en el espacio.')
        entries = [entry for entry in formset.forms if entry.cleaned_data and not entry.cleaned_data.get('DELETE')]
        if entries and form.cleaned_data['measurement_method'] not in ('surface', 'area', 'walls'):
            form.add_error('measurement_method', 'Los descuentos de área solo se aplican a superficies en m². Elimina los descuentos para cambiar la medición.')
        net = form.gross_quantity - sum((entry.instance.area for entry in entries), Decimal('0'))
        if net <= 0:
            form.add_error(None, 'La suma de los descuentos debe ser menor que el área total. El área final debe ser mayor que cero.')
        changed = net != previous_quantity or form.cleaned_data.get('quantity_unit') != previous_unit
        updates = []
        if surface:
            for estimate in instance.estimates.exclude(status=Estimate.COMPLETED):
                if not estimate.follows_space and not estimate.is_finishing:
                    continue
                required_type = {'vinyl': 'floor', 'drywall': 'ceiling'}.get(estimate.calculation_kind, 'wall')
                if estimate.is_finishing and instance.surface_type != required_type:
                    form.add_error('surface_type', 'Esta superficie tiene actividades en curso. Conserva su tipo de superficie o crea otra.')
                    continue
                params = dict(estimate.calculation_parameters)
                try:
                    next_quantity = work_quantity(estimate.calculation_kind, instance, params, net)
                except ValidationError as exc:
                    form.add_error(None, f'La estimación de {estimate.activity.name} necesita revisión: {"; ".join(exc.messages)}')
                    continue
                if estimate.follows_space and (next_quantity != estimate.measured_quantity or
                    estimate.calculation_kind == 'vinyl' and params != estimate.calculation_parameters):
                    updates.append((estimate.pk, next_quantity, params))
        if (changed or updates) and active_count:
            if form.cleaned_data.get('quantity_unit') != previous_unit:
                form.add_error('measurement_method', 'Hay estimaciones en curso vinculadas a esta unidad. Crea otro elemento para utilizar una unidad diferente.')
            elif not form.cleaned_data.get('confirm_recalculation'):
                form.add_error('confirm_recalculation', 'Confirma el recálculo de las estimaciones en curso antes de guardar las nuevas medidas.')
        if not form.errors:
            with transaction.atomic():
                obj = form.save(commit=False)
                obj.needs_measurement_review = False
                obj.save()
                formset.instance = obj
                formset.save()
                for estimate_id, quantity, params in updates:
                    Estimate.objects.filter(pk=estimate_id).update(quantity_snapshot=quantity,
                        direct_quantity=None, calculation_parameters=params)
            messages.success(request, 'Superficie y descuentos guardados correctamente.')
            if request.POST.get('save_action') == 'add_another':
                return redirect('core:surface_new', space_id=space.pk)
            return redirect('core:space_detail', pk=space.pk)
    return render(request, 'core/surface_form.html', {
        'form': form, 'formset': formset, 'surface': surface, 'space': space,
        'title': 'Editar superficie o elemento' if surface else 'Agregar superficie o elemento',
        'active_count': active_count, 'completed_count': completed_count,
        'eyebrow': f'{space.project.name} / {space.name}',
        'cancel_url': reverse('core:space_detail', args=[space.pk]),
        'delete_url': reverse('core:delete', args=['superficie', surface.pk]) if surface else None,
    })
