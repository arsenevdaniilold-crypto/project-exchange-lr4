from django import forms

from modules.projects.repository import subjects


class ProjectMetadataForm(forms.Form):
    subject_id = forms.TypedChoiceField(label="Предмет", coerce=int)
    title = forms.CharField(label="Название проекта", max_length=180)
    topic = forms.CharField(label="Тема", max_length=180)
    description = forms.CharField(label="Описание", max_length=5000, widget=forms.Textarea(attrs={"rows": 4}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subject_id"].choices = [("", "Выберите предмет"), *subjects().values_list("pk", "name")]
