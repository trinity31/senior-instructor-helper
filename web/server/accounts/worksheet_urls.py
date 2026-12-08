from django.urls import path
from . import worksheet_views as views
from . import worksheet_share_views as sharing
urlpatterns=[
 path('shared/<str:token>/',sharing.public,name='worksheet_shared'),
 path('shared/<str:token>/images/<uuid:image_id>/',sharing.image,name='worksheet_shared_image'),
 path('<uuid:worksheet_id>/approved/<uuid:approval_id>/sharing/',sharing.manage,name='worksheet_sharing'),
 path('',views.index,name='worksheets'),
 path('new/',views.new,name='worksheet_new'),
 path('<uuid:worksheet_id>/edit/',views.edit,name='worksheet_edit'),
 path('<uuid:worksheet_id>/upload/',views.upload,name='worksheet_upload'),
 path('<uuid:worksheet_id>/save/',views.save,name='worksheet_save'),
 path('<uuid:worksheet_id>/rewrite/',views.rewrite,name='worksheet_rewrite'),
 path('<uuid:worksheet_id>/preview/',views.preview,name='worksheet_preview'),
 path('<uuid:worksheet_id>/approve/',views.approve,name='worksheet_approve'),
 path('<uuid:worksheet_id>/approved/<uuid:approval_id>/',views.approved,name='worksheet_approved'),
 path('<uuid:worksheet_id>/images/<uuid:image_id>/',views.image,name='worksheet_image'),
]
