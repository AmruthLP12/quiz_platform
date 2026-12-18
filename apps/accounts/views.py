from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from apps.dashboard.services import calendar

from .forms import ProfileForm


@login_required
def profile(request):
    user = request.user
    form = ProfileForm(request.POST or None, initial={"first_name": user.first_name, "last_name": user.last_name})
    if request.method == "POST" and form.is_valid():
        user.first_name = form.cleaned_data["first_name"].strip()
        user.last_name = form.cleaned_data["last_name"].strip()
        user.save(update_fields=["first_name", "last_name"])
        messages.success(request, "Name saved.")
        return redirect("profile")
    return render(request, "accounts/profile.html", {
        "form": form,
        "has_password": user.has_usable_password(),  # Google-only users have none until they set one
        **calendar(user),
    })
