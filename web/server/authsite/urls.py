from django.urls import include, path
from web.server.accounts import views, preparation_views
from web.server.accounts import worksheet_views, manual_views
from web.server.accounts.reflections import reflections
from web.server.accounts.preparation_copy import copy_lesson
urlpatterns = [
    path("display-theme/", views.display_theme, name="display_theme"),
    path('prepare/<uuid:preparation_id>/copy/', copy_lesson, name='member_preparation_copy'),
    path('prepare/<uuid:prep_id>/reflections/', reflections, name='lesson_notes'),
    path('worksheets/<uuid:sheet_id>/reflections/', reflections, name='sheet_notes'),
    path('prepare/<uuid:preparation_id>/edit/', manual_views.edit, name='member_manual_edit'),
    path('prepare/<uuid:preparation_id>/manual/<uuid:revision_id>/', manual_views.preview, name='member_manual_preview'),
]
urlpatterns += [path('prepare/<uuid:preparation_id>/delete/', preparation_views.preparation_delete, name='member_preparation_delete'), path('prepare/new/', preparation_views.preparation_new, name='member_preparation_new')]
urlpatterns += [path('worksheets/', include('web.server.accounts.worksheet_urls')), path('prepare/<uuid:preparation_id>/worksheet/new/', worksheet_views.from_preparation, name='worksheet_from_preparation'), path('static/worksheets.css', worksheet_views.css, name='worksheet_css'), path('static/worksheets.js', worksheet_views.javascript, name='worksheet_js'),path('prepare/<uuid:preparation_id>/approve/', preparation_views.preparation_approve, name='member_approve'), path('prepare/<uuid:preparation_id>/approved/<uuid:approval_id>/', preparation_views.preparation_approved, name='member_approved'),path('static/chat.css', views.chat_css, name='chat_css'),path('static/preparation.js', views.preparation_js, name='preparation_js'), path('prepare/<uuid:preparation_id>/status/', preparation_views.preparation_status, name='member_preparation_status'), path('prepare/<uuid:preparation_id>/send/', preparation_views.preparation_send, name='member_send'), path('prepare/key/', preparation_views.key_settings, name='member_key'), path('prepare/', preparation_views.preparation_list, name='member_preparations'), path('prepare/<uuid:preparation_id>/', preparation_views.preparation_detail, name='member_preparation'), path("static/auth.css", views.auth_css, name="auth_css"), path("", views.landing, name="landing"), path("home/", views.home, name="home"), path("accounts/", include("allauth.account.urls"))]

urlpatterns += [path("static/product.css", views.product_css, name="product_css"),
                path("static/design-tokens.css", views.design_tokens_css, name="design_tokens_css")]
