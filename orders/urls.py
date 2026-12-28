from django.urls import path

from . import views

urlpatterns = [
    path("", views.order_form, name="order_form"),
    path("nova/", views.new_order, name="new_order"),
    path("pregled/", views.review, name="review"),
    path("snimka/<int:photo_id>/", views.thumbnail, name="thumbnail"),
    path("snimka/<int:photo_id>/premahni/", views.remove_photo, name="remove_photo"),
    path("izprati/", views.send, name="send"),
    path("blagodarim/", views.thanks, name="thanks"),
]
