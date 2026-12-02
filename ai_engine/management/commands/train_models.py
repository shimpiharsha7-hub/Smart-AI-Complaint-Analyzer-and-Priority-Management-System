from django.core.management.base import BaseCommand

from ai_engine import training


class Command(BaseCommand):
    help = "Train, evaluate and save the complaint category and priority models."

    def add_arguments(self, parser):
        parser.add_argument("--quick", action="store_true", help="Reuse previously selected algorithms (no CV).")
        parser.add_argument("--no-feedback", action="store_true",
                            help="Do not add admin-reviewed complaints from the database as training data.")

    def handle(self, *args, **opts):
        feedback = []
        if not opts["no_feedback"]:
            try:
                from complaints.models import Complaint
                feedback = [{"text": f"{c.title}. {c.description}", "category": c.category, "priority": c.priority}
                            for c in Complaint.objects.filter(reviewed_at__isnull=False)]
            except Exception as e:  # database may not exist yet on the very first build
                self.stdout.write(self.style.WARNING(f"Feedback rows not loaded ({e.__class__.__name__}); "
                                                     "training on the bundled dataset only."))
        m = training.train_models(feedback=feedback, quick=opts["quick"], log=self.stdout.write)
        for task in ("category", "priority"):
            t = m[task]["test"]
            self.stdout.write(self.style.SUCCESS(
                f"{task}: {m[task]['algorithm']} · accuracy {t['accuracy']:.3f} · precision {t['precision_macro']:.3f}"
                f" · recall {t['recall_macro']:.3f} · macro-F1 {t['f1_macro']:.3f} (held-out synthetic issues)"))
