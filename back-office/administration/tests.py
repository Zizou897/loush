import shutil
import tempfile
from unittest import mock

from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from gestion.models import Agency, AgencyMember, Commission
from partenariat.models import AgencyRealEstate
from propriete.models import Localite, Photo, Proprietes, TypePropriete
from reserves.models import ContactUs

from . import security
from .models import AuditEntry, StaffProfile

PASSWORD = "mot-de-passe-de-test-42"
PLAIN = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@override_settings(STORAGES=PLAIN, SECURE_SSL_REDIRECT=False, ALLOWED_HOSTS=["testserver"])
class Base(TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.mkdtemp()
        storage = FileSystemStorage(location=cls._tmp)
        cls._patches = [
            mock.patch.object(Proprietes._meta.get_field(name), "storage", storage)
            for name in ("mandat", "doc_propriete", "doc_identite")
        ]
        for patch in cls._patches:
            patch.start()
        cls._media = override_settings(MEDIA_ROOT=cls._tmp)
        cls._media.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._media.disable()
        for patch in cls._patches:
            patch.stop()
        shutil.rmtree(cls._tmp, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        cls.staff = {}
        for role in ("super_admin", "moderateur", "conseiller", "finance"):
            user = User.objects.create_user(f"{role}@test.local", password=PASSWORD, first_name=role)
            StaffProfile.objects.create(user=user, role=role)
            cls.staff[role] = user
        cls.agency = Agency.objects.create(name="Agence A", phone="+226 00000001", publish=True)
        cls.agent = User.objects.create_user("agent@test.local", password=PASSWORD)
        cls.member = AgencyMember.objects.create(user=cls.agent, agency=cls.agency)
        cls.locality = Localite.objects.create(name="Cissin", publish=True)
        cls.villa = TypePropriete.objects.create(libele="Villa", publish=True)

    def as_staff(self, role):
        user = self.staff[role]
        self.client.force_login(user)
        session = self.client.session
        session["bo_2fa"] = user.pk
        session.save()
        return user

    def pending(self, title="Villa en attente", complete=True):
        listing = Proprietes.objects.create(
            titre_annonce=title, type_propriete=self.villa, localite=self.locality,
            agency=self.agency, prix_propriete=150000, status="à louer",
            moderation="validation", submitted_at=timezone.now(),
            description="<p>Une description.</p>",
        )
        for index in range(6):
            photo = Photo.objects.create(title=f"p{index}", picture=f"uploads/p{index}.jpg")
            listing.pictures.add(photo)
        if complete:
            listing.mandat.save("m.pdf", ContentFile(b"%PDF-1.4"), save=False)
            listing.doc_propriete.save("p.pdf", ContentFile(b"%PDF-1.4"), save=False)
            listing.save()
        return listing

    def ticks(self):
        return {f"ctl_{k}": "on" for k in ("photos_nettes", "prix", "localisation", "mandat", "propriete")}


class AccessTests(Base):
    def test_every_page_requires_a_staff_session(self):
        for name in ("bo-tableau", "bo-validation", "bo-en-ligne", "bo-agences", "bo-demandes",
                     "bo-commissions", "bo-facturation", "bo-equipe", "bo-journal", "bo-parametres"):
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 302)
                self.assertIn("/connexion/", response["Location"])

    def test_password_alone_or_agency_account_is_not_enough(self):
        self.client.force_login(self.staff["super_admin"])  # sans double authentification
        self.assertEqual(self.client.get(reverse("bo-tableau")).status_code, 302)
        self.client.force_login(self.agent)
        session = self.client.session
        session["bo_2fa"] = self.agent.pk
        session.save()
        self.assertEqual(self.client.get(reverse("bo-tableau")).status_code, 302)

    def test_agency_account_cannot_pass_the_login(self):
        response = self.client.post(reverse("bo-connexion"), {"email": "agent@test.local", "password": PASSWORD})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Identifiants incorrects")

    def test_two_step_login_with_enrolment_and_no_replay(self):
        email = "moderateur@test.local"
        response = self.client.post(reverse("bo-connexion"), {"email": email, "password": PASSWORD})
        self.assertRedirects(response, reverse("bo-verification"), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse("bo-verification")), "<svg")
        profile = StaffProfile.objects.get(user__username=email)
        code = security.code_at(profile.totp_secret, security.current_step())
        response = self.client.post(reverse("bo-verification"), {"code": code})
        self.assertContains(response, "codes de secours")
        self.assertEqual(self.client.get(reverse("bo-tableau")).status_code, 200)
        profile.refresh_from_db()
        self.assertTrue(profile.totp_confirmed)
        self.assertEqual(len(profile.backup_codes), 8)

        self.client.post(reverse("bo-deconnexion"))
        self.client.post(reverse("bo-connexion"), {"email": email, "password": PASSWORD})
        response = self.client.post(reverse("bo-verification"), {"code": code})
        self.assertContains(response, "Code incorrect")

    def test_three_failures_lock_the_account(self):
        for _ in range(3):
            self.client.post(reverse("bo-connexion"), {"email": "finance@test.local", "password": "faux"})
        response = self.client.post(reverse("bo-connexion"), {"email": "finance@test.local", "password": PASSWORD})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(security.is_locked(StaffProfile.objects.get(user__username="finance@test.local")))

    def test_backup_code_works_once(self):
        profile = StaffProfile.objects.get(user=self.staff["finance"])
        profile.totp_secret, profile.totp_confirmed = security.new_secret(), True
        profile.save()
        code = security.new_backup_codes(profile)[0]
        self.assertTrue(security.use_backup_code(profile, code.upper()))
        self.assertFalse(security.use_backup_code(profile, code))

    def test_all_pages_render_for_super_admin(self):
        self.as_staff("super_admin")
        listing = self.pending()
        application = AgencyRealEstate.objects.create(name_agency="Demande", phone="70123456")
        urls = [reverse(n) for n in (
            "bo-tableau", "bo-validation", "bo-validation-export", "bo-en-ligne", "bo-agences",
            "bo-agences-export", "bo-inviter-agence", "bo-commissions", "bo-commissions-export",
            "bo-facturation", "bo-equipe", "bo-journal", "bo-journal-export", "bo-parametres")]
        urls += [reverse("bo-examen", args=[listing.pk]), reverse("bo-agence", args=[self.agency.pk]),
                 reverse("bo-demande-agence", args=[application.pk]), reverse("bo-recherche") + "?q=Villa",
                 reverse("bo-membre", args=[StaffProfile.objects.get(user=self.staff["finance"]).pk]),
                 reverse("bo-document", args=[listing.pk, "mandat"])]
        urls += [reverse("bo-demandes") + f"?onglet={t}" for t in
                 ("visites", "recherches", "proprietaires", "alertes", "messages", "newsletter")]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_roles_are_enforced(self):
        listing = self.pending()
        self.as_staff("finance")
        self.client.post(reverse("bo-examen", args=[listing.pk]), {"action": "publier", **self.ticks()})
        listing.refresh_from_db()
        self.assertFalse(listing.publish)
        self.assertEqual(self.client.get(reverse("bo-demandes")).status_code, 403)
        self.assertEqual(self.client.get(reverse("bo-document", args=[listing.pk, "mandat"])).status_code, 404)
        self.as_staff("moderateur")
        self.assertEqual(self.client.get(reverse("bo-commissions")).status_code, 403)
        self.assertEqual(self.client.post(reverse("bo-bareme"), {}).status_code, 403)


class ModerationTests(Base):
    def post(self, listing, action, **data):
        return self.client.post(reverse("bo-examen", args=[listing.pk]), {"action": action, **data})

    def test_publication_requires_every_control(self):
        self.as_staff("moderateur")
        listing = self.pending()
        self.post(listing, "publier", ctl_prix="on", description="Texte.")
        listing.refresh_from_db()
        self.assertFalse(listing.publish)
        self.assertEqual(listing.controls, {"prix": True})
        self.assertNotIn(listing, Proprietes.objects.public())

        self.post(listing, "publier", description="Texte <b>vérifié</b>.", **self.ticks())
        listing.refresh_from_db()
        self.assertTrue(listing.publish)
        self.assertIsNotNone(listing.verified_at)
        self.assertIn("&lt;b&gt;", listing.description)
        self.assertIn(listing, Proprietes.objects.public())
        self.assertTrue(AuditEntry.objects.filter(reference=listing.reference, action__contains="publié").exists())

    def test_missing_title_deed_blocks_publication(self):
        self.as_staff("moderateur")
        listing = self.pending(complete=False)
        self.post(listing, "publier", **self.ticks())
        listing.refresh_from_db()
        self.assertFalse(listing.publish)

    def test_corrections_then_refusal(self):
        self.as_staff("moderateur")
        listing = self.pending()
        self.post(listing, "corrections", reason="Prix à confirmer", message="")
        listing.refresh_from_db()
        self.assertEqual(listing.moderation, "validation")
        self.post(listing, "corrections", reason="Prix à confirmer", message="Merci de confirmer.")
        listing.refresh_from_db()
        self.assertEqual((listing.moderation, listing.corrections_count), ("corrections", 1))
        other = self.pending("Autre")
        self.post(other, "refuser", message="Bien introuvable.")
        other.refresh_from_db()
        self.assertEqual(other.moderation, "refusee")

    def test_bulk_publish_skips_unready_listings_and_withdraw(self):
        self.as_staff("super_admin")
        ready = self.pending("Prête")
        ready.controls = {k[4:]: True for k in self.ticks()}
        ready.save()
        unready = self.pending("Pas prête")
        self.client.post(reverse("bo-publier-lot"), {"bien": [ready.pk, unready.pk]})
        ready.refresh_from_db()
        unready.refresh_from_db()
        self.assertTrue(ready.publish)
        self.assertFalse(unready.publish)
        self.post(ready, "retirer", message="Signalement confirmé.")
        ready.refresh_from_db()
        self.assertFalse(ready.publish)


class PartnerTests(Base):
    def application(self, **extra):
        values = {"name_agency": "Nouvelle Agence", "name_representative": "Awa Test",
                  "phone": "+226 70 12 34 56", "email": "awa@nouvelle.test", "city": "Ouagadougou"}
        values.update(extra)
        return AgencyRealEstate.objects.create(**values)

    def submit(self, item, action, **extra):
        data = {"name_agency": item.name_agency, "name_representative": item.name_representative,
                "phone": item.phone, "email": item.email, "city": item.city, "action": action}
        data.update(extra)
        return self.client.post(reverse("bo-demande-agence", args=[item.pk]), data)

    def test_account_exists_only_after_validation(self):
        item = self.application()
        self.assertFalse(User.objects.filter(username="awa@nouvelle.test").exists())
        self.as_staff("conseiller")
        self.submit(item, "activer")  # sans RCCM
        self.assertFalse(Agency.objects.filter(name="Nouvelle Agence").exists())
        response = self.submit(item, "activer", rccm="BF-OUA-1")
        self.assertRedirects(response, reverse("bo-lien"), fetch_redirect_response=False)
        user = User.objects.get(username="awa@nouvelle.test")
        self.assertFalse(user.has_usable_password())
        self.assertEqual(user.agency_member.role, "responsable")
        link = self.client.session["bo_activation_link"]["url"]
        self.assertIn("/espace-agence/activer/", link)
        self.assertTrue(default_token_generator.check_token(user, link.rstrip("/").rsplit("/", 1)[1]))
        self.assertContains(self.client.get(reverse("bo-lien")), "wa.me/22670123456")
        self.assertEqual(self.client.get(reverse("bo-lien")).status_code, 302)  # une seule fois

    def test_moderator_cannot_activate(self):
        item = self.application()
        self.as_staff("moderateur")
        self.submit(item, "activer", rccm="BF-OUA-1")
        item.refresh_from_db()
        self.assertEqual(item.stage, "recue")

    def test_suspending_hides_listings(self):
        listing = self.pending()
        Proprietes.objects.filter(pk=listing.pk).update(publish=True)
        self.as_staff("conseiller")
        url = reverse("bo-agence", args=[self.agency.pk])
        self.client.post(url, {"action": "suspendre", "reason": "Litiges"})
        self.assertNotIn(listing, Proprietes.objects.public())
        self.client.post(url, {"action": "reactiver"})
        self.assertIn(listing, Proprietes.objects.public())

    def test_staff_accounts_cannot_be_taken_over_from_an_agency_page(self):
        intruder = AgencyMember.objects.create(user=self.staff["super_admin"], agency=self.agency)
        self.as_staff("conseiller")
        self.client.post(reverse("bo-agence", args=[self.agency.pk]), {"action": "lien", "member": intruder.pk})
        self.assertNotIn("bo_activation_link", self.client.session)
        self.client.post(reverse("bo-agence", args=[self.agency.pk]), {
            "action": "inviter", "full_name": "X", "identifier": "finance@test.local", "role": "agent"})
        self.assertFalse(AgencyMember.objects.filter(user=self.staff["finance"]).exists())


class FinanceAndSystemTests(Base):
    def test_invoice_then_payment(self):
        item = Commission.objects.create(
            agency=self.agency, listing_label="Villa", kind="location", amount=200000, rate=10,
            commission=20000, concluded_on=timezone.localdate())
        self.as_staff("finance")
        url = reverse("bo-commission", args=[item.pk])
        self.client.post(url, {"action": "encaisser"})
        item.refresh_from_db()
        self.assertEqual(item.status, "a_facturer")
        self.client.post(url, {"action": "facturer", "rate": "nan"})
        item.refresh_from_db()
        self.assertEqual(item.status, "a_facturer")
        self.client.post(url, {"action": "facturer", "rate": "7,5"})
        item.refresh_from_db()
        self.assertEqual((item.status, item.commission), ("facturee", 15000))
        self.assertTrue(item.invoice_number.startswith("F-"))
        self.assertContains(self.client.get(reverse("bo-facture", args=[item.pk])), "Quinze mille francs CFA")
        self.client.post(url, {"action": "encaisser"})
        item.refresh_from_db()
        self.assertEqual(item.status, "encaissee")

    def test_a_super_admin_always_remains(self):
        other = User.objects.create_user("second@test.local", password=PASSWORD)
        second = StaffProfile.objects.create(user=other, role="super_admin")
        first = StaffProfile.objects.get(user=self.staff["super_admin"])
        self.as_staff("super_admin")
        self.client.post(reverse("bo-membre", args=[first.pk]), {"action": "desactiver"})
        first.user.refresh_from_db()
        self.assertTrue(first.user.is_active)  # son propre compte
        self.client.post(reverse("bo-membre", args=[second.pk]), {"action": "desactiver"})
        other.refresh_from_db()
        self.assertFalse(other.is_active)

    def test_invited_staff_gets_no_django_admin_rights(self):
        self.as_staff("super_admin")
        self.client.post(reverse("bo-equipe"), {
            "full_name": "Nouveau Membre", "email": "n@test.local", "phone": "70 12 34 56",
            "role": "moderateur"})
        user = User.objects.get(username="n@test.local")
        self.assertFalse(user.is_staff or user.is_superuser or user.has_usable_password())

    def test_invited_member_sets_a_password_with_the_link(self):
        from .views.system import activation_path

        user = User(username="invite@test.local", email="invite@test.local")
        user.set_unusable_password()
        user.save()
        StaffProfile.objects.create(user=user, role="moderateur")
        response = self.client.get(activation_path(user), follow=True)
        self.assertTrue(response.context["validlink"])
        response = self.client.post(response.request["PATH_INFO"], {
            "new_password1": PASSWORD, "new_password2": PASSWORD})
        self.assertRedirects(response, reverse("bo-connexion"), fetch_redirect_response=False)
        user.refresh_from_db()
        self.assertTrue(user.check_password(PASSWORD))

    def test_agency_link_does_not_work_on_the_back_office(self):
        from .views.system import activation_path

        response = self.client.get(activation_path(self.agent), follow=True)
        self.assertFalse(response.context["validlink"])

    def test_demand_handling_and_audit_is_append_only(self):
        message = ContactUs.objects.create(name="A", email="a@test.local", subject="S", message="M")
        self.as_staff("conseiller")
        self.client.post(reverse("bo-demande-etat", args=["messages", message.pk]))
        message.refresh_from_db()
        self.assertTrue(message.publish)
        entry = AuditEntry.objects.first()
        entry.action = "autre"
        with self.assertRaises(ValueError):
            entry.save()


@override_settings(BACKOFFICE_ONLY_EMAILS=["super_admin@test.local"])
class FirewallTests(Base):
    """Liste blanche des comptes et bannissement des adresses IP."""

    def login(self, email, password=PASSWORD, ip="203.0.113.7"):
        return self.client.post(
            reverse("bo-connexion"), {"email": email, "password": password}, REMOTE_ADDR=ip
        )

    def test_unknown_account_is_refused_then_banned_after_five_tries(self):
        from .models import IpBlock

        # Une faute de frappe ne bannit pas : refus simple, compté comme un échec
        response = self.login("intrus@exemple.com", "nimporte")
        self.assertContains(response, "Identifiants incorrects")
        self.assertIsNone(IpBlock.objects.get(ip="203.0.113.7").banned_until)
        self.assertRedirects(self.login("super_admin@test.local"), reverse("bo-verification"),
                             fetch_redirect_response=False)
        # Cinq essais avec des adresses inconnues : l'IP est bannie
        self.client.logout()
        for _ in range(5):
            self.login("intrus@exemple.com", "nimporte")
        self.assertEqual(self.client.get(reverse("bo-connexion"), REMOTE_ADDR="203.0.113.7").status_code, 403)
        self.assertEqual(self.login("super_admin@test.local").status_code, 403)
        # Une autre IP n'est pas touchée
        self.assertEqual(self.client.get(reverse("bo-connexion"), REMOTE_ADDR="198.51.100.2").status_code, 200)

    def test_invited_member_without_password_is_sent_to_its_link(self):
        from .models import IpBlock

        user = self.staff["moderateur"]
        user.set_unusable_password()
        user.save()
        response = self.login("moderateur@test.local", "nimporte")
        self.assertContains(response, "pas encore activé")
        self.assertFalse(IpBlock.objects.filter(ip="203.0.113.7", failures__gt=0).exists())

    def test_member_added_by_the_owner_may_sign_in(self):
        response = self.login("moderateur@test.local")
        self.assertRedirects(response, reverse("bo-verification"), fetch_redirect_response=False)

    def test_allowed_account_reaches_the_code_step(self):
        response = self.login("super_admin@test.local")
        self.assertRedirects(response, reverse("bo-verification"), fetch_redirect_response=False)

    def test_repeated_failures_ban_the_ip(self):
        for _ in range(4):
            self.assertEqual(self.login("super_admin@test.local", "mauvais").status_code, 200)
        self.login("super_admin@test.local", "mauvais")
        self.assertEqual(self.client.get(reverse("bo-connexion"), REMOTE_ADDR="203.0.113.7").status_code, 403)

    def test_removed_account_loses_its_session(self):
        user = self.as_staff("moderateur")
        self.assertEqual(self.client.get(reverse("bo-tableau")).status_code, 200)
        StaffProfile.objects.filter(user=user).delete()
        self.assertEqual(self.client.get(reverse("bo-tableau")).status_code, 302)

    def test_unban_command(self):
        from io import StringIO

        from django.core.management import call_command

        for _ in range(5):
            self.login("intrus@exemple.com")
        self.assertEqual(self.client.get(reverse("bo-connexion"), REMOTE_ADDR="203.0.113.7").status_code, 403)
        call_command("bannissements", lever="203.0.113.7", stdout=StringIO())
        self.assertEqual(self.client.get(reverse("bo-connexion"), REMOTE_ADDR="203.0.113.7").status_code, 200)



@override_settings(
    BACKOFFICE_OWNER_EMAIL="super_admin@test.local",
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class OwnerTests(Base):
    """Seul l'administrateur principal crée les membres ; ils reçoivent leur lien par e-mail."""

    def setUp(self):
        self.second = User.objects.create_user("second@test.local", password=PASSWORD)
        StaffProfile.objects.create(user=self.second, role="super_admin")

    def invite(self, email="nouveau@test.local", role="super_admin"):
        return self.client.post(reverse("bo-equipe"), {
            "full_name": "Awa Ouédraogo", "email": email, "phone": "70 12 34 56", "role": role})

    def test_owner_creates_an_admin_who_gets_the_link_by_email(self):
        from django.core import mail

        self.as_staff("super_admin")
        response = self.invite()
        self.assertRedirects(response, reverse("bo-lien"), fetch_redirect_response=False)
        profile = StaffProfile.objects.get(user__username="nouveau@test.local")
        self.assertEqual((profile.role, profile.phone), ("super_admin", "70 12 34 56"))
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ["nouveau@test.local"])
        self.assertIn("/activer/", sent.body)
        self.assertIn("Choisir mon mot de passe", sent.alternatives[0][0])

        page = self.client.get(reverse("bo-lien"))
        self.assertContains(page, "E-mail envoyé à")
        self.assertContains(page, "https://wa.me/22670123456?text=")
        self.assertContains(page, "administration%20LouhSira")

    def test_failed_email_still_offers_whatsapp(self):
        self.as_staff("super_admin")
        with mock.patch("django.core.mail.EmailMultiAlternatives.send", side_effect=OSError("smtp")):
            self.invite()
        self.assertTrue(StaffProfile.objects.filter(user__username="nouveau@test.local").exists())
        page = self.client.get(reverse("bo-lien"))
        self.assertContains(page, "pas pu partir")
        self.assertContains(page, "https://wa.me/22670123456")

    def test_other_super_admin_cannot_manage_the_team(self):
        self.client.force_login(self.second)
        session = self.client.session
        session["bo_2fa"] = self.second.pk
        session.save()
        page = self.client.get(reverse("bo-equipe"))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, "Créer et envoyer l’accès")
        self.invite()
        self.assertFalse(User.objects.filter(username="nouveau@test.local").exists())
        owner = StaffProfile.objects.get(user=self.staff["super_admin"])
        self.assertEqual(self.client.get(reverse("bo-membre", args=[owner.pk])).status_code, 403)

    def test_phone_is_required(self):
        self.as_staff("super_admin")
        response = self.client.post(reverse("bo-equipe"), {
            "full_name": "X", "email": "x@test.local", "phone": "12", "role": "moderateur"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="x@test.local").exists())


class CookieTests(TestCase):
    def test_session_cookie_survives_links_opened_from_mail_apps(self):
        # En Strict, un lien d'accès ouvert depuis Gmail ou WhatsApp paraît invalide
        from django.conf import settings

        self.assertEqual(settings.SESSION_COOKIE_SAMESITE, "Lax")
