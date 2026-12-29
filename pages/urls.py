from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("kontakti/", views.contacts, name="contacts"),
    path("socialni-mrezhi/", views.social, name="social"),
    path("qr/<slug:key>.svg", views.qr_svg, name="qr"),
    path("poveritelnost/", views.privacy, name="privacy"),
]
