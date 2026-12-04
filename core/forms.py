from django import forms


class StyledFormMixin:
    """Adds the design-system CSS classes to every widget."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            w = field.widget
            if isinstance(w, (forms.CheckboxInput,)):
                w.attrs.setdefault("class", "checkbox")
            elif isinstance(w, forms.CheckboxSelectMultiple):
                w.attrs.setdefault("class", "check-list")
            elif isinstance(w, (forms.Select, forms.SelectMultiple)):
                w.attrs.setdefault("class", "select")
            elif isinstance(w, forms.Textarea):
                w.attrs.setdefault("class", "textarea")
                w.attrs.setdefault("rows", 5)
            elif isinstance(w, forms.ClearableFileInput) or isinstance(w, forms.FileInput):
                w.attrs.setdefault("class", "file-input")
            else:
                w.attrs.setdefault("class", "input")
            # (a "required" attribute on each box of a multi-checkbox list would force ticking ALL of them)
            if field.required and not isinstance(w, (forms.CheckboxInput, forms.CheckboxSelectMultiple)):
                w.attrs.setdefault("required", "required")
