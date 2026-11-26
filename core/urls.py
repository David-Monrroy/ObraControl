from django.urls import path

from . import views


app_name = 'core'

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('obras/', views.project_list, name='project_list'),
    path('obras/nueva/', views.project_form, name='project_new'),
    path('obras/<int:pk>/', views.project_detail, name='project_detail'),
    path('obras/<int:pk>/editar/', views.project_form, name='project_edit'),
    path('obras/<int:project_id>/espacios/nuevo/', views.space_form, name='space_new'),
    path('espacios/<int:pk>/editar/', views.space_form, name='space_edit'),
    path('espacios/<int:pk>/', views.space_detail, name='space_detail'),
    path('espacios/<int:space_id>/superficies/nueva/', views.surface_form, name='surface_new'),
    path('superficies/<int:pk>/editar/', views.surface_form, name='surface_edit'),
    path('catalogo/', views.catalog, name='catalog'),
    path('actividades/nueva/', views.activity_form, name='activity_new'),
    path('actividades/<int:pk>/editar/', views.activity_form, name='activity_edit'),
    path('materiales/nuevo/', views.material_form, name='material_new'),
    path('materiales/<int:pk>/editar/', views.material_form, name='material_edit'),
    path('estimaciones/', views.estimate_list, name='estimate_list'),
    path('estimaciones/nueva/', views.estimate_form, name='estimate_new'),
    path('estimaciones/<int:pk>/', views.estimate_detail, name='estimate_detail'),
    path('estimaciones/<int:pk>/editar/', views.estimate_form, name='estimate_edit'),
    path('estimaciones/<int:pk>/material/nuevo/', views.estimate_material_form, name='estimate_material_new'),
    path('estimaciones/<int:pk>/estado/', views.estimate_status, name='estimate_status'),
    path('material-estimado/<int:pk>/editar/', views.estimate_material_form, name='estimate_material_edit'),
    path('material-estimado/<int:pk>/consumo/nuevo/', views.consumption_form, name='consumption_new'),
    path('consumos/<int:pk>/editar/', views.consumption_form, name='consumption_edit'),
    path('consumos-panete/<int:pk>/editar/', views.consumption_form, name='plaster_consumption_edit'),
    path('reportes/', views.report, name='report'),
    path('reportes/excel/', views.report_excel, name='report_excel'),
    path('eliminar/<str:kind>/<int:pk>/', views.delete_record, name='delete'),
]
