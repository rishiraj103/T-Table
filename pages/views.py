from django.http import Http404
from django.shortcuts import render
from django.template import TemplateDoesNotExist
from django.template.loader import get_template

# The folders under /templates that hold public pages. A request for
# /auth/login.html renders templates/auth/login.html, and so on, which keeps the
# pages' existing relative links (e.g. href="signup.html") working unchanged.
PAGE_SECTIONS = {"auth", "app"}


def home(request):
    return render(request, "index.html")


def page(request, section, name):
    if section not in PAGE_SECTIONS:
        raise Http404
    template_name = f"{section}/{name}.html"
    try:
        get_template(template_name)
    except TemplateDoesNotExist:
        raise Http404
    return render(request, template_name)


def not_found(request, exception=None):
    return render(request, "404.html", status=404)
