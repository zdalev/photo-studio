from django.urls import path

from . import views

urlpatterns = [
    path("", views.order_form, name="order_form"),
    path("pregled/", views.review, name="review"),
]
