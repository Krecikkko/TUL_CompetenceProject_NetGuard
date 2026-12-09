from django.contrib import admin

from .models import AnalysisConfiguration, Detection, NetworkFlow, TimeWindow

# Administrative operations (Django admin) require a staff account (NFR06); regular users only read the API.
admin.site.register(AnalysisConfiguration)
admin.site.register(Detection)
admin.site.register(TimeWindow)
admin.site.register(NetworkFlow)
