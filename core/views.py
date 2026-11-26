from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.contrib.auth.views import redirect_to_login
from django.db import transaction
from django.db.models import Count, ProtectedError
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .forms import (ActivityForm, ConsumptionForm, PlasterConsumptionForm, EstimateForm,
                    EstimateMaterialForm, MaterialForm, ProjectForm)
from .models import Activity, Consumption, PlasterConsumption, Estimate, EstimateMaterial, Material, Project, Space, Surface, SurfaceDeduction
from .space_views import space_form, space_detail, surface_form
from .finishing_forms import FinishingForm
from .finishing import RULES, wall_length


def dashboard(request):
    recent = Estimate.objects.select_related('space__project', 'surface', 'activity')[:5]
    complete = Estimate.objects.filter(status=Estimate.COMPLETED).prefetch_related(
        'materials__consumptions', 'materials__plaster_consumptions', 'materials__material')
    over_count = sum(1 for item in complete for line in item.materials.all()
        for row in line.comparison_rows if row['difference'] > 0)
    return render(request, 'core/dashboard.html', {
        'project_count': Project.objects.count(),
        'space_count': Space.objects.count(),
        'estimate_count': Estimate.objects.count(),
        'over_count': over_count,
        'recent': recent,
        'projects': Project.objects.annotate(space_count=Count('spaces', distinct=True))[:4],
    })


def project_list(request):
    projects = Project.objects.annotate(space_count=Count('spaces', distinct=True),
                                        estimate_count=Count('spaces__estimates', distinct=True))
    return render(request, 'core/project_list.html', {'projects': projects})


def project_detail(request, pk):
    project = get_object_or_404(Project, pk=pk)
    spaces = project.spaces.annotate(estimate_count=Count('estimates', distinct=True), surface_count=Count('surfaces', distinct=True)).prefetch_related('surfaces__deductions')
    estimates = Estimate.objects.filter(space__project=project).select_related('space', 'surface', 'activity')[:8]
    return render(request, 'core/project_detail.html', {
        'project': project, 'spaces': spaces, 'estimates': estimates,
    })


def project_form(request, pk=None):
    project = get_object_or_404(Project, pk=pk) if pk else None
    form = ProjectForm(request.POST or None, instance=project)
    if request.method == 'POST' and form.is_valid():
        project = form.save()
        messages.success(request, 'Obra guardada correctamente.')
        return redirect('core:project_detail', pk=project.pk)
    return render(request, 'core/simple_form.html', {
        'form': form, 'title': 'Editar obra' if project else 'Nueva obra',
        'eyebrow': 'Obras', 'description': 'Identifica la obra donde registrarás espacios y actividades.',
        'cancel_url': reverse('core:project_detail', args=[project.pk]) if project else reverse('core:project_list'),
        'delete_url': reverse('core:delete', args=['obra', project.pk]) if project else None,
    })



@user_passes_test(lambda user: user.is_superuser, login_url='admin:login')
def catalog(request):
    return render(request, 'core/catalog.html', {
        'activities': Activity.objects.all(), 'materials': Material.objects.all(),
    })


@user_passes_test(lambda user: user.is_superuser, login_url='admin:login')
def activity_form(request, pk=None):
    activity = get_object_or_404(Activity, pk=pk) if pk else None
    form = ActivityForm(request.POST or None, instance=activity)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Actividad guardada correctamente.')
        return redirect('core:catalog')
    return render(request, 'core/simple_form.html', {
        'form': form, 'title': 'Editar actividad' if activity else 'Nueva actividad',
        'eyebrow': 'Catálogo de actividades',
        'description': 'Escribe el nombre y la unidad de la actividad. Las medidas se registran en cada espacio.',
        'cancel_url': reverse('core:catalog'), 'form_kind': 'activity',
        'delete_url': reverse('core:delete', args=['actividad', activity.pk]) if activity else None,
    })


@user_passes_test(lambda user: user.is_superuser, login_url='admin:login')
def material_form(request, pk=None):
    material = get_object_or_404(Material, pk=pk) if pk else None
    form = MaterialForm(request.POST or None, instance=material)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Material guardado correctamente.')
        return redirect('core:catalog')
    return render(request, 'core/simple_form.html', {
        'form': form, 'title': 'Editar material' if material else 'Nuevo material',
        'eyebrow': 'Catálogo de materiales',
        'description': 'La unidad debe ser la que registrarás al estimar y anotar el consumo real.',
        'cancel_url': reverse('core:catalog'),
        'delete_url': reverse('core:delete', args=['material', material.pk]) if material else None,
    })


def estimate_list(request):
    estimates = Estimate.objects.select_related('space__project', 'surface', 'activity')
    project_id = request.GET.get('project')
    if project_id and project_id.isdigit():
        estimates = estimates.filter(space__project_id=project_id)
    return render(request, 'core/estimate_list.html', {
        'estimates': estimates, 'projects': Project.objects.all(), 'selected_project': project_id,
    })


def estimate_form(request, pk=None):
    estimate = get_object_or_404(Estimate, pk=pk) if pk else None
    estimable_surfaces = Surface.objects.exclude(surface_type='floor')
    available_activities = Activity.objects.all() if estimate else Activity.objects.exclude(calculation_kind='vinyl')
    if not estimate and request.method == 'GET':
        surface_id = request.GET.get('surface', '')
        floor = Surface.objects.filter(pk=surface_id, surface_type='floor').first() if surface_id.isdigit() else None
        if floor:
            return redirect('core:space_detail', pk=floor.space_id)
    if not estimate and request.method == 'GET' and (
        not estimable_surfaces.exists() or not available_activities.exists() or not Material.objects.exists()):
        return render(request, 'core/estimate_setup.html', {
            'has_spaces': estimable_surfaces.exists(), 'has_activities': available_activities.exists(),
            'has_materials': Material.objects.exists(),
            'only_floors': Surface.objects.filter(surface_type='floor').exists() and not estimable_surfaces.exists(),
        })

    prefix = None if estimate else 'estimate'
    initial = {}
    if not estimate and request.method == 'GET':
        initial_space = request.GET.get('space', '')
        if initial_space.isdigit():
            initial['space'] = int(initial_space)
        initial_surface = request.GET.get('surface', '')
        if initial_surface.isdigit():
            selected_surface = Surface.objects.filter(pk=initial_surface).first()
            if selected_surface:
                initial.update(space=selected_surface.space_id, surfaces=[selected_surface.pk])
    form = EstimateForm(request.POST or None, instance=estimate, prefix=prefix, initial=initial)
    activity_value = form['activity'].value()
    chosen_activity = Activity.objects.filter(pk=activity_value).first() if str(activity_value).isdigit() else None
    kind = estimate.calculation_kind if estimate else chosen_activity.calculation_kind if chosen_activity else 'generic'
    surface_values = form['surfaces'].value() or []
    chosen_surfaces = Surface.objects.filter(pk__in=[v for v in surface_values if str(v).isdigit()]).prefetch_related('deductions')
    finishing_form = FinishingForm(request.POST if request.method == 'POST' else None, prefix='finish',
        kind=kind, surfaces=chosen_surfaces, estimate=estimate, activity=chosen_activity)
    line_form = EstimateMaterialForm(request.POST or None, prefix='material', activity=chosen_activity) if not estimate else None
    form_valid = form.is_valid() if request.method == 'POST' else False
    line_valid = (finishing_form.is_valid() if kind != 'generic' else line_form.is_valid() if line_form else True) if request.method == 'POST' else True
    if request.method == 'POST' and form_valid and line_valid:
        with transaction.atomic():
            objects = form.save()
            if kind != 'generic':
                finishing_form.save(objects)
            elif line_form:
                for obj in objects:
                    EstimateMaterial.objects.create(estimate=obj, **line_form.cleaned_data)
        messages.success(request, f'Se guardaron {len(objects)} estimaciones individuales.' if len(objects) > 1 else 'Estimación guardada correctamente.')
        if len(objects) > 1:
            return redirect('core:space_detail', pk=objects[0].space_id)
        return redirect('core:estimate_detail', pk=objects[0].pk)

    finishing_materials = Material.available_for_estimates()
    if finishing_form.preserve_material:
        finishing_materials = finishing_materials | Material.objects.filter(pk=finishing_form.automatic_material.pk)
    return render(request, 'core/estimate_form.html', {
        'form': form, 'line_form': line_form, 'estimate': estimate, 'finishing_form': finishing_form,
        'finishing_rules': RULES, 'existing_kind': estimate.calculation_kind if estimate else None,
        'finishing_kind': kind,
        'estimate_state': {'kind': estimate.calculation_kind, 'activity_id': estimate.activity_id,
            'completed': estimate.status == Estimate.COMPLETED,
            'drywall_parameters': {key: estimate.calculation_parameters.get(key, RULES['drywall'][key]) for key in ('sheet_width', 'sheet_length')} if estimate.calculation_kind == 'drywall' else None,
            'lock_activity': bool(form.fields['activity'].disabled),
            'preserve_material': finishing_form.preserve_material,
            'material_id': finishing_form.line.material_id if finishing_form.line else None} if estimate else None,
        'surfaces_data': [
            {'id': surface.pk, 'space_id': surface.space_id, 'name': surface.name,
             'type': surface.surface_type, 'type_label': surface.get_surface_type_display(),
             'quantity': str(surface.net_quantity) if surface.net_quantity is not None else None,
             'gross': str(surface.gross_quantity) if surface.gross_quantity is not None else None,
             'deducted': str(surface.deducted_quantity), 'unit': surface.quantity_unit,
             'width': str(surface.width) if surface.width else None, 'height': str(surface.height) if surface.height else None,
             'floor_parts': surface.floor_parts,
             'wall_length': str(wall_length(surface)[0]) if wall_length(surface)[0] else None,
             'edit_url': reverse('core:surface_edit', args=[surface.pk]),
             'needs_review': surface.needs_measurement_review}
            for surface in form.fields['surfaces'].queryset
        ],
        'activities_data': [
            {'id': activity.pk, 'name': activity.name, 'unit': activity.quantity_unit, 'types': activity.allowed_surface_types,
             'kind': activity.calculation_kind, 'material_id': activity.material_id}
            for activity in available_activities
        ],
        'materials_data': [
            {'id': material.pk, 'name': material.name, 'unit': material.unit}
            for material in Material.available_for_estimates()
        ] if line_form else [],
        'finishing_materials': list(finishing_materials.values('id', 'name', 'unit')),
        'saved_measurement': {'quantity': str(estimate.measured_quantity), 'unit': estimate.quantity_unit, 'activity_id': estimate.activity_id}
            if estimate and estimate.status == Estimate.COMPLETED else None,
    })


def estimate_detail(request, pk):
    estimate = get_object_or_404(
        Estimate.objects.select_related('space__project', 'surface', 'activity').prefetch_related(
            'materials__material', 'materials__consumptions', 'materials__plaster_consumptions'), pk=pk)
    lines = list(estimate.materials.all())
    return render(request, 'core/estimate_detail.html', {
        'estimate': estimate, 'lines': lines,
    })


def estimate_material_form(request, pk):
    # pk is an estimate on creation and a material line on edit.
    editing = request.resolver_match.url_name == 'estimate_material_edit'
    line = get_object_or_404(EstimateMaterial, pk=pk) if editing else None
    estimate = line.estimate if line else get_object_or_404(Estimate, pk=pk)
    if estimate.is_finishing:
        return redirect('core:estimate_edit', pk=estimate.pk)
    if not line and estimate.materials.exists():
        messages.info(request, 'Esta estimación ya tiene su material asignado.')
        return redirect('core:estimate_detail', pk=estimate.pk)
    form = EstimateMaterialForm(request.POST or None, instance=line, estimate=estimate)
    if request.method == 'POST' and form.is_valid():
        material = form.cleaned_data['material']
        duplicate = estimate.materials.filter(material=material)
        if line:
            duplicate = duplicate.exclude(pk=line.pk)
        if duplicate.exists():
            form.add_error('material', 'Este material ya está en la estimación.')
        else:
            obj = form.save(commit=False)
            obj.estimate = estimate
            obj.save()
            messages.success(request, 'Material estimado guardado.')
            return redirect('core:estimate_detail', pk=estimate.pk)
    return render(request, 'core/material_line_form.html', {
        'form': form, 'estimate': estimate, 'line': line,
    })


def consumption_form(request, pk):
    route = request.resolver_match.url_name
    editing = route in ('consumption_edit', 'plaster_consumption_edit')
    model = PlasterConsumption if route == 'plaster_consumption_edit' else Consumption
    consumption = get_object_or_404(model, pk=pk) if editing else None
    line = consumption.line if consumption else get_object_or_404(EstimateMaterial, pk=pk)
    plaster = line.is_plaster and (not editing or model is PlasterConsumption)
    if model is PlasterConsumption and not line.is_plaster:
        raise Http404
    if plaster and line.estimate.status == Estimate.COMPLETED:
        messages.info(request, 'Reabre la actividad para registrar o editar el consumo de sus materiales.')
        return redirect('core:estimate_detail', pk=line.estimate_id)
    form = (PlasterConsumptionForm(request.POST or None, instance=consumption or PlasterConsumption(line=line))
        if plaster else ConsumptionForm(request.POST or None, instance=consumption, line=line))
    if request.method == 'POST' and form.is_valid():
        entry = form.save(commit=False)
        entry.line = line
        with transaction.atomic():
            entry.save()
            if line.estimate.status == Estimate.PLANNED:
                line.estimate.status = Estimate.IN_PROGRESS
                line.estimate.save(update_fields=['status'])
        messages.success(request, 'Consumo registrado correctamente.')
        return redirect('core:estimate_detail', pk=line.estimate_id)
    return render(request, 'core/plaster_consumption_form.html' if plaster else 'core/consumption_form.html', {
        'form': form, 'line': line, 'consumption': consumption,
    })


@require_POST
def estimate_status(request, pk):
    estimate = get_object_or_404(Estimate, pk=pk)
    new_status = request.POST.get('status')
    if new_status not in (Estimate.IN_PROGRESS, Estimate.COMPLETED):
        raise Http404
    estimate.status = new_status
    estimate.save(update_fields=['status'])
    messages.success(request, 'Estado actualizado.')
    return redirect('core:estimate_detail', pk=pk)


def report_lines(request):
    lines = EstimateMaterial.objects.select_related('estimate__space__project', 'estimate__surface', 'estimate__activity', 'material').prefetch_related('consumptions', 'plaster_consumptions')
    project_id = request.GET.get('project', '')
    status = request.GET.get('status', '')
    if project_id.isdigit():
        lines = lines.filter(estimate__space__project_id=project_id)
    if status in dict(Estimate.STATUSES):
        lines = lines.filter(estimate__status=status)
    return lines, project_id, status


def report_work(project_id, status):
    work = Estimate.objects.filter(calculation_kind='scraping').select_related('surface', 'space__project', 'activity')
    if project_id.isdigit(): work = work.filter(space__project_id=project_id)
    if status in dict(Estimate.STATUSES): work = work.filter(status=status)
    return work


def report(request):
    lines, project_id, status = report_lines(request)
    work = report_work(project_id, status)
    return render(request, 'core/report.html', {
        'lines': lines, 'projects': Project.objects.all(),
        'selected_project': project_id, 'selected_status': status,
        'status_choices': Estimate.STATUSES,
        'work_estimates': work,
    })


def report_excel(request):
    from .report_excel import MIME_TYPE, build_report_workbook

    lines, project_id, status = report_lines(request)
    with transaction.atomic():
        content = build_report_workbook(lines, report_work(project_id, status), project_id, status)
    response = HttpResponse(content, content_type=MIME_TYPE)
    response['Content-Disposition'] = 'attachment; filename="ObraControl_reporte.xlsx"'
    return response


def delete_record(request, kind, pk):
    if kind in ('actividad', 'material') and not request.user.is_superuser:
        return redirect_to_login(request.get_full_path(), login_url=reverse('admin:login'))
    models = {
        'obra': (Project, 'core:project_list'),
        'espacio': (Space, 'core:project_list'),
        'superficie': (Surface, 'core:project_list'),
        'actividad': (Activity, 'core:catalog'),
        'material': (Material, 'core:catalog'),
        'estimacion': (Estimate, 'core:estimate_list'),
        'linea': (EstimateMaterial, 'core:estimate_list'),
        'consumo': (Consumption, 'core:estimate_list'),
        'consumo-panete': (PlasterConsumption, 'core:estimate_list'),
    }
    if kind not in models:
        raise Http404
    model, fallback = models[kind]
    obj = get_object_or_404(model, pk=pk)
    if kind == 'consumo-panete' and obj.line.estimate.status == Estimate.COMPLETED:
        messages.info(request, 'Reabre la actividad para eliminar este consumo.')
        return redirect('core:estimate_detail', pk=obj.line.estimate_id)
    if kind == 'linea' and obj.estimate.is_finishing:
        messages.info(request, 'El producto forma parte de la fórmula de esta actividad. Puedes editar el cálculo o eliminar la estimación completa.')
        return redirect('core:estimate_edit', pk=obj.estimate_id)
    if kind == 'espacio':
        return_url = reverse('core:project_detail', args=[obj.project_id])
    elif kind == 'superficie':
        return_url = reverse('core:space_detail', args=[obj.space_id])
    elif kind == 'linea':
        return_url = reverse('core:estimate_detail', args=[obj.estimate_id])
    elif kind in ('consumo', 'consumo-panete'):
        return_url = reverse('core:estimate_detail', args=[obj.line.estimate_id])
    else:
        return_url = reverse(fallback)

    descriptions = {
        'obra': ('esta obra', 'También se eliminarán sus espacios, superficies, descuentos, estimaciones y consumos registrados.'),
        'espacio': ('este espacio', 'También se eliminarán sus superficies, descuentos, estimaciones y consumos registrados.'),
        'superficie': ('esta superficie', 'También se eliminarán sus descuentos, estimaciones y consumos registrados. Los demás elementos del espacio se conservarán.'),
    }
    noun, description = descriptions.get(kind, ('este registro', 'Se eliminará este registro y la información que dependa de él.'))
    impact = []
    if kind in descriptions:
        surfaces = Surface.objects.filter(space__project=obj) if kind == 'obra' else (
            Surface.objects.filter(space=obj) if kind == 'espacio' else Surface.objects.filter(pk=obj.pk))
        estimates = Estimate.objects.filter(surface__in=surfaces)
        counts = []
        if kind == 'obra':
            counts.append(('Espacios', obj.spaces.count()))
        if kind != 'superficie':
            counts.append(('Superficies y elementos', surfaces.count()))
        counts.extend([
            ('Áreas a descontar', SurfaceDeduction.objects.filter(surface__in=surfaces).count()),
            ('Estimaciones', estimates.count()),
            ('Registros de material', EstimateMaterial.objects.filter(estimate__in=estimates).count()),
            ('Registros de consumo', Consumption.objects.filter(line__estimate__in=estimates).count()
                + PlasterConsumption.objects.filter(line__estimate__in=estimates).count()),
        ])
        impact = [{'label': label, 'count': count} for label, count in counts if count]
    context = {
        'record': obj, 'kind': kind, 'cancel_url': return_url,
        'delete_title': f'¿Seguro que quieres eliminar {noun}?',
        'record_name': getattr(obj, 'name', str(obj)),
        'description': description, 'impact': impact,
    }
    if request.method == 'GET' and request.headers.get('Accept') == 'application/json':
        return JsonResponse({key: context[key] for key in ('delete_title', 'record_name', 'description', 'impact')})
    if request.method == 'POST':
        if (kind in descriptions or kind == 'consumo-panete') and request.POST.get('confirm_delete') != 'yes':
            context['confirmation_error'] = 'Confirma la eliminación con el botón “Sí, eliminar”.'
            return render(request, 'core/confirm_delete.html', context, status=400)
        try:
            obj.delete()
            messages.success(request, 'Registro eliminado.')
        except ProtectedError:
            messages.error(request, 'No se puede eliminar: hay registros que lo utilizan.')
        return redirect(return_url)
    return render(request, 'core/confirm_delete.html', context)
