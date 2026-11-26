from django.contrib import admin

from .models import Activity, Consumption, PlasterConsumption, Estimate, EstimateMaterial, Material, Project, Space, Surface, SurfaceDeduction
from .forms import ActivityForm, MaterialForm


class ProgrammerOnlyAdmin(admin.ModelAdmin):
    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


@admin.register(Activity)
class ActivityAdmin(ProgrammerOnlyAdmin):
    form = ActivityForm
    fields = ['name', 'quantity_unit', 'allowed_surface_types', 'material', 'calculation_kind', 'description',
        'plaster_yield_13', 'plaster_yield_14', 'plaster_bucket_liters']
    readonly_fields = ['calculation_kind']
    list_display = ['name', 'quantity_unit', 'allowed_surface_types', 'material']
    search_fields = ['name']


@admin.register(Material)
class MaterialAdmin(ProgrammerOnlyAdmin):
    form = MaterialForm
    list_display = ['name', 'unit']
    search_fields = ['name']


admin.site.register([Project, Space, Surface, Estimate, EstimateMaterial, Consumption, PlasterConsumption, SurfaceDeduction])
