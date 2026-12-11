from django.http import Http404
from django.shortcuts import render
from django.template import TemplateDoesNotExist
from django.template.loader import get_template
from django.views.decorators.csrf import ensure_csrf_cookie

# The folders under /templates that hold public pages. A request for
# /auth/login.html renders templates/auth/login.html, and so on, which keeps the
# pages' existing relative links (e.g. href="signup.html") working unchanged.
PAGE_SECTIONS = {"auth", "app"}


def home(request):
    return render(request, "index.html")


# ensure_csrf_cookie makes sure the browser has a `csrftoken` cookie. The pages'
# JavaScript copies it into an X-CSRFToken header on every POST to the API;
# another website can't read our cookies, so it can't forge that header.
@ensure_csrf_cookie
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
