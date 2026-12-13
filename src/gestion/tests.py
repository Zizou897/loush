import io
import shutil
import tempfile
from datetime import date, timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from propriete.corbeille import purge_expired
from propriete.models import TRASH_DAYS, Localite, Proprietes, TypePropriete
from reserves.models import Alert, Reservation

from . import services
from .models import Agency, AgencyMember, Commission, Lease, RentPayment

PLAIN_STATIC = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@override_settings(STORAGES=PLAIN_STATIC, SECURE_SSL_REDIRECT=False)
class BaseCase(TestCase):
    @classmethod
    def setUpClass(cls):
        cls._media = tempfile.mkdtemp()
        cls._override = override_settings(MEDIA_ROOT=cls._media)
        cls._override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._override.disable()
        shutil.rmtree(cls._media, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        cls.locality = Localite.objects.create(name="Ouaga 2000", publish=True)
        cls.villa = TypePropriete.objects.create(libele="Villa", publish=True)
        cls.land = TypePropriete.objects.create(libele="Terrain", publish=True)
        cls.agency = Agency.objects.create(name="Agence A", phone="+226 00000001", publish=True)
        cls.other = Agency.objects.create(name="Agence B", phone="+226 00000002", publish=True)
        cls.user = User.objects.create_user("a", password="x")
        cls.member = AgencyMember.objects.create(user=cls.user, agency=cls.agency)
        other_user = User.objects.create_user("b", password="x")
        AgencyMember.objects.create(user=other_user, agency=cls.other)
        cls.other_user = other_user
        cls.listing = cls.make("Villa A", agency=cls.agency, publish=True)
        cls.draft = cls.make("Brouillon A", agency=cls.agency)

    @classmethod
    def make(cls, title, **extra):
        values = {
            "titre_annonce": title,
            "type_propriete": cls.villa,
            "localite": cls.locality,
            "prix_propriete": 200000,
            "status": "à louer",
        }
        values.update(extra)
        return Proprietes.objects.create(**values)


class MarketplaceTests(BaseCase):
    def test_public_pages_render(self):
        for name in (
            "welcome", "catalogue", "about", "contact", "agence", "owner-page",
            "home-searcher", "alertes", "favoris", "condition-generale-utilisation",
        ):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_unpublished_listing_is_private(self):
        url = self.draft.get_absolute_url()
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.other_user)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.user)
        self.assertContains(self.client.get(url), "Aperçu privé")

    def test_rented_and_unpublished_listings_are_not_listed(self):
        self.make("Louée", agency=self.agency, publish=True, disponibilite="loue")
        response = self.client.get(reverse("catalogue"))
        self.assertContains(response, "Villa A")
        self.assertNotContains(response, "Louée")
        self.assertNotContains(response, "Brouillon A")

    def test_filters(self):
        self.make("Parcelle", type_propriete=self.land, status="à vendre", publish=True,
                  prix_propriete=9000000)
        land = self.client.get(reverse("catalogue"), {"transaction": "terrains"})
        self.assertEqual([p.titre_annonce for p in land.context["results"]], ["Parcelle"])
        cheap = self.client.get(reverse("catalogue"), {"budget_max": "500 000"})
        self.assertEqual([p.titre_annonce for p in cheap.context["results"]], ["Villa A"])
        junk = self.client.get(reverse("catalogue"), {"localite": "x", "budget_min": "-", "page": "99"})
        self.assertEqual(junk.status_code, 200)

    def test_visit_request_is_recorded(self):
        url = self.listing.get_absolute_url()
        form = self.client.get(url).context["form"]
        day = form.fields["visit_date"].choices[0][0]
        response = self.client.post(url, {
            "name_of_reserver": "Awa", "phone": "70 12 34 56",
            "visit_date": day, "visit_slot": "Matin",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Reservation.objects.get().propriete_reserve, self.listing)

    def test_visit_request_rejects_bad_phone(self):
        url = self.listing.get_absolute_url()
        response = self.client.post(url, {
            "name_of_reserver": "Awa", "phone": "abc", "visit_date": "Demain", "visit_slot": "Matin",
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Reservation.objects.exists())

    def test_alert_and_partner_forms(self):
        self.client.post(reverse("alertes"), {"phone": "+226 70 12 34 56", "budget_max": "150000"})
        self.assertEqual(Alert.objects.get().budget_max, 150000)
        response = self.client.post(reverse("agence"), {
            "name_agency": "Nouvelle", "city": "Ouagadougou", "name_representative": "X",
            "function": "Autre", "phone": "70123456", "portfolio": "20 à 100", "consent": "on",
        })
        self.assertEqual(response.status_code, 302)


class HeroAndLoginTests(BaseCase):
    def test_home_hero_uses_real_counts_and_invites_partners(self):
        response = self.client.get(reverse("welcome"))
        self.assertEqual(response.context["total"], Proprietes.objects.public().count())
        self.assertContains(response, "en ligne")
        self.assertContains(response, "Voir les biens")
        self.assertContains(response, "Devenir partenaire")
        self.assertContains(response, reverse("agence"))
        # Aucun bien visité : on n'affiche pas un chiffre qui n'existe pas
        self.assertEqual(response.context["verified_total"], 0)
        self.assertNotContains(response, "par notre équipe")

    def test_login_page_shows_partner_proof_and_signup_path(self):
        response = self.client.get(reverse("agence-connexion"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["partner_count"], 2)
        self.assertEqual(response.context["online_count"], Proprietes.objects.public().count())
        self.assertContains(response, reverse("agence") + "#inscription")
        self.assertContains(response, 'autocomplete="current-password"')

    def test_suspended_agency_is_not_counted_as_partner(self):
        self.other.publish = False
        self.other.save()
        response = self.client.get(reverse("agence-connexion"))
        self.assertEqual(response.context["partner_count"], 1)

    def test_failed_login_keeps_identifier_and_announces_error(self):
        response = self.client.post(reverse("agence-connexion"), {"username": "a", "password": "faux"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'role="alert"')
        self.assertContains(response, "Identifiant ou mot de passe incorrect")
        self.assertContains(response, 'value="a"')

    def test_activation_page_guides_a_validated_agency(self):
        from .onboarding import activation_path

        response = self.client.get(activation_path(self.user), follow=True)
        self.assertContains(response, "Choisissez votre mot de passe")
        self.assertContains(response, "<strong>a</strong>", html=False)  # identifiant de connexion
        self.assertContains(response, 'autocomplete="new-password"')
        self.assertContains(response, "Agence A")
        self.assertEqual(response.context["partner_count"], 2)

    def test_activation_mismatch_is_reported_next_to_the_field(self):
        from .onboarding import activation_path

        first = self.client.get(activation_path(self.user), follow=True)
        url = first.redirect_chain[-1][0]
        response = self.client.post(url, {"new_password1": "Mot-de-passe-solide-7", "new_password2": "autre chose"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'aria-invalid="true"')
        self.assertContains(response, 'id="erreur-mdp2"')
        self.assertNotContains(response, 'id="erreur-mdp2" role="alert" data-match-error hidden')

    def test_weak_password_is_reported_under_the_first_field(self):
        from .onboarding import activation_path

        url = self.client.get(activation_path(self.user), follow=True).redirect_chain[-1][0]
        response = self.client.post(url, {"new_password1": "12345678", "new_password2": "12345678"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="erreur-mdp1"')
        self.assertContains(response, "trop courant")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("x"))  # rien n'a changé

    def test_valid_activation_saves_the_password(self):
        from .onboarding import activation_path

        url = self.client.get(activation_path(self.user), follow=True).redirect_chain[-1][0]
        password = "Mot-de-passe-solide-7"
        response = self.client.post(url, {"new_password1": password, "new_password2": password})
        self.assertRedirects(response, reverse("agence-connexion"), fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(password))

    def test_expired_activation_link_offers_a_way_out(self):
        response = self.client.get(reverse("agence-activer", args=["abc", "token-invalide"]))
        self.assertContains(response, "Ce lien n’est plus valable")
        self.assertContains(response, "https://wa.me/")
        self.assertContains(response, reverse("agence-connexion"))

    def test_successful_login_goes_to_the_dashboard(self):
        response = self.client.post(reverse("agence-connexion"), {"username": "a", "password": "x"})
        self.assertRedirects(response, reverse("agence-tableau"), fetch_redirect_response=False)


class AgencyIsolationTests(BaseCase):
    def test_login_and_membership_required(self):
        response = self.client.get(reverse("agence-tableau"))
        self.assertIn(reverse("agence-connexion"), response["Location"])
        self.client.force_login(User.objects.create_user("sans", password="x"))
        self.assertEqual(self.client.get(reverse("agence-tableau")).status_code, 403)

    def test_all_agency_pages_render(self):
        self.client.force_login(self.user)
        for name in (
            "agence-tableau", "agence-biens", "agence-bien-nouveau", "agence-proprietaires",
            "agence-locataires", "agence-paiements", "agence-paiement-nouveau",
            "agence-demandes", "agence-equipe", "agence-paiements-export",
        ):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        url = reverse("agence-bien-modifier", args=[self.listing.pk])
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_other_agency_data_is_unreachable(self):
        lease = Lease.objects.create(
            bien=self.listing, tenant_name="Secret", monthly_rent=100, start_date=date(2026, 1, 1)
        )
        payment = RentPayment.objects.create(
            lease=lease, period=date(2026, 1, 1), amount_due=100, amount_paid=100
        )
        lead = Reservation.objects.create(name_of_reserver="Client", propriete_reserve=self.listing)
        self.client.force_login(self.other_user)
        for url in (
            reverse("agence-bien-modifier", args=[self.listing.pk]),
            reverse("agence-quittance", args=[payment.pk]),
            reverse("agence-bien-mandat", args=[self.listing.pk]),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)
        for name, args, data in (
            ("agence-bien-etat", [self.listing.pk], {"action": "vendu"}),
            ("agence-bail-fin", [lease.pk], {}),
            ("agence-demande-maj", [lead.pk], {"lead_status": "sans_suite"}),
            ("agence-quittance-envoyer", [payment.pk], {}),
        ):
            with self.subTest(name=name):
                self.assertEqual(self.client.post(reverse(name, args=args), data).status_code, 404)
        self.assertNotContains(self.client.get(reverse("agence-paiements") + "?mois=2026-01"), "Secret")
        response = self.client.post(reverse("agence-paiement-nouveau"), {
            "lease": lease.pk, "month": "2026-02", "amount": 50,
            "method": "especes", "paid_on": "2026-02-02",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(RentPayment.objects.count(), 1)


class ListingFormTests(BaseCase):
    def payload(self, **extra):
        data = {
            "status": "à louer", "type_propriete": self.villa.pk, "titre_annonce": "Nouveau",
            "localite": self.locality.pk, "prix_propriete": 150000, "action": "brouillon",
            "description_text": "<script>alert(1)</script>",
        }
        data.update(extra)
        return data

    def image(self, name):
        buffer = io.BytesIO()
        Image.new("RGB", (4, 4), "red").save(buffer, "PNG")
        return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")

    def test_draft_is_scoped_and_description_escaped(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("agence-bien-nouveau"), self.payload())
        self.assertEqual(response.status_code, 302)
        listing = Proprietes.objects.get(titre_annonce="Nouveau")
        self.assertEqual(listing.agency, self.agency)
        self.assertFalse(listing.publish)
        self.assertEqual(listing.moderation, "brouillon")
        self.assertNotIn("<script>", listing.description)
        self.assertTrue(listing.reference.startswith("LS-"))

    def test_submission_needs_photos_and_mandate(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("agence-bien-nouveau"), self.payload(action="envoyer"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("photos", response.context["form"].errors)
        self.assertIn("mandat", response.context["form"].errors)
        self.assertIn("doc_propriete", response.context["form"].errors)

    def test_complete_submission_goes_to_review(self):
        self.client.force_login(self.user)
        with tempfile.TemporaryDirectory() as private:
            storage = FileSystemStorage(location=private)
            mandate = Proprietes._meta.get_field("mandat")
            title_deed = Proprietes._meta.get_field("doc_propriete")
            with mock.patch.object(mandate, "storage", storage), \
                    mock.patch.object(title_deed, "storage", storage):
                response = self.client.post(reverse("agence-bien-nouveau"), self.payload(
                    action="envoyer",
                    photos=[self.image(f"{n}.png") for n in range(6)],
                    mandat=SimpleUploadedFile("m.pdf", b"%PDF-1.4 test"),
                    doc_propriete=SimpleUploadedFile("p.pdf", b"%PDF-1.4 test"),
                ))
        self.assertEqual(response.status_code, 302)
        listing = Proprietes.objects.get(titre_annonce="Nouveau")
        self.assertEqual(listing.moderation, "validation")
        self.assertEqual(listing.pictures.count(), 6)
        self.assertFalse(listing.publish)
        self.assertIsNotNone(listing.submitted_at)

    def test_fake_pdf_and_non_image_are_refused(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("agence-bien-nouveau"), self.payload(
            mandat=SimpleUploadedFile("m.pdf", b"<html></html>"),
            photos=[SimpleUploadedFile("x.png", b"not an image")],
        ))
        self.assertIn("mandat", response.context["form"].errors)
        self.assertIn("photos", response.context["form"].errors)

    def test_changing_price_sends_listing_back_to_review(self):
        Proprietes.objects.filter(pk=self.listing.pk).update(verified_at=date(2026, 1, 1))
        self.client.force_login(self.user)
        self.client.post(
            reverse("agence-bien-modifier", args=[self.listing.pk]),
            self.payload(titre_annonce="Villa A", prix_propriete=999000),
        )
        self.listing.refresh_from_db()
        self.assertIsNone(self.listing.verified_at)
        self.assertFalse(self.listing.publish)
        self.assertEqual(self.listing.moderation, "validation")


class TrashTests(BaseCase):
    def delete(self, listing, user=None):
        self.client.force_login(user or self.user)
        return self.client.post(
            reverse("agence-bien-etat", args=[listing.pk]), {"action": "supprimer"}, follow=True
        )

    def test_delete_moves_listing_to_trash_and_off_marketplace(self):
        url = self.listing.get_absolute_url()
        self.assertContains(self.client.get(reverse("catalogue")), "Villa A")
        response = self.delete(self.listing)
        self.assertContains(response, "corbeille")
        self.listing = Proprietes.with_trash.get(pk=self.listing.pk)
        self.assertIsNotNone(self.listing.deleted_at)
        self.assertFalse(self.listing.publish)
        self.assertFalse(Proprietes.objects.filter(pk=self.listing.pk).exists())
        self.client.logout()
        self.assertNotContains(self.client.get(reverse("catalogue")), "Villa A")
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertNotContains(self.client.get(reverse("agence-biens")), "Villa A")
        self.assertContains(self.client.get(reverse("agence-corbeille")), "Villa A")

    def test_restore_puts_it_back_online(self):
        self.delete(self.listing)
        response = self.client.post(reverse("agence-bien-restaurer", args=[self.listing.pk]), follow=True)
        self.assertContains(response, "restauré")
        item = Proprietes.objects.get(pk=self.listing.pk)
        self.assertTrue(item.publish)
        self.assertIsNone(item.deleted_at)
        self.client.logout()
        self.assertContains(self.client.get(reverse("catalogue")), "Villa A")

    def test_restoring_an_offline_listing_keeps_it_offline(self):
        self.delete(self.draft)
        self.client.post(reverse("agence-bien-restaurer", args=[self.draft.pk]))
        self.assertFalse(Proprietes.objects.get(pk=self.draft.pk).publish)

    def test_other_agency_cannot_delete_or_restore(self):
        self.assertEqual(self.delete(self.listing, user=self.other_user).status_code, 404)
        self.assertTrue(Proprietes.objects.filter(pk=self.listing.pk).exists())
        self.delete(self.listing)
        self.client.force_login(self.other_user)
        response = self.client.post(reverse("agence-bien-restaurer", args=[self.listing.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertNotContains(self.client.get(reverse("agence-corbeille")), "Villa A")

    def test_listing_with_running_lease_cannot_be_deleted(self):
        Lease.objects.create(
            bien=self.listing, tenant_name="Awa", monthly_rent=100000, start_date=date.today()
        )
        response = self.delete(self.listing)
        self.assertContains(response, "bail en cours")
        self.assertTrue(Proprietes.objects.filter(pk=self.listing.pk).exists())

    def test_purge_after_thirty_days(self):
        self.delete(self.listing)
        self.delete(self.draft)
        Proprietes.with_trash.filter(pk=self.listing.pk).update(
            deleted_at=timezone.now() - timedelta(days=TRASH_DAYS + 1)
        )
        Proprietes.with_trash.filter(pk=self.draft.pk).update(
            deleted_at=timezone.now() - timedelta(days=TRASH_DAYS - 1)
        )
        removed, kept = purge_expired()
        self.assertEqual((removed, kept), (1, []))
        self.assertFalse(Proprietes.with_trash.filter(pk=self.listing.pk).exists())
        self.assertTrue(Proprietes.with_trash.filter(pk=self.draft.pk).exists())

    def test_purge_removes_visit_requests_and_keeps_listings_with_leases(self):
        gone = self.make("Vieux bien", agency=self.agency, publish=True)
        Reservation.objects.create(
            name_of_reserver="Moussa", phone="70000000", propriete_reserve=gone,
            visit_date="Demain", visit_slot="Matin",
        )
        leased = self.make("Loué", agency=self.agency)
        Lease.objects.create(
            bien=leased, tenant_name="Awa", monthly_rent=1, start_date=date.today(),
            end_date=date.today(),
        )
        for item in (gone, leased):
            item.trash()
        Proprietes.with_trash.filter(pk__in=[gone.pk, leased.pk]).update(
            deleted_at=timezone.now() - timedelta(days=TRASH_DAYS + 5)
        )
        removed, kept = purge_expired()
        self.assertEqual(removed, 1)
        self.assertEqual([k.pk for k in kept], [leased.pk])
        self.assertEqual(Reservation.objects.count(), 0)

    def test_days_left(self):
        self.delete(self.listing)
        item = Proprietes.with_trash.get(pk=self.listing.pk)
        self.assertEqual(item.trash_days_left, TRASH_DAYS)


class CommissionTests(BaseCase):
    def state(self, listing, action):
        self.client.force_login(self.user)
        self.client.post(reverse("agence-bien-etat", args=[listing.pk]), {"action": action})

    def test_renting_an_online_listing_creates_one_commission(self):
        self.state(self.listing, "loue")
        self.state(self.listing, "disponible")
        self.state(self.listing, "loue")
        commission = Commission.objects.get()
        self.assertEqual((commission.amount, commission.commission), (200000, 20000))

    def test_never_published_listing_creates_none(self):
        self.state(self.draft, "loue")
        self.assertFalse(Commission.objects.exists())


class RentTests(BaseCase):
    def setUp(self):
        self.lease = Lease.objects.create(
            bien=self.listing, tenant_name="Locataire", tenant_phone="70123456",
            monthly_rent=100000, due_day=1, start_date=date(2026, 1, 1),
        )
        self.client.force_login(self.user)

    def pay(self, amount, month="2026-01"):
        return self.client.post(reverse("agence-paiement-nouveau"), {
            "lease": self.lease.pk, "month": month, "amount": amount,
            "method": "orange", "paid_on": timezone.localdate().isoformat(),
        })

    def test_statuses_and_grace_period(self):
        period = date(2026, 3, 1)
        status = lambda today: services.rent_rows(self.agency, period, today)[0]["status"]
        self.assertEqual(status(date(2026, 3, 6)), "attente")
        self.assertEqual(status(date(2026, 3, 7)), "impaye")

    def test_arrears_survive_a_new_month(self):
        late = services.arrears(self.agency, today=date(2026, 3, 2))
        self.assertEqual([r["period"] for r in late], [date(2026, 1, 1), date(2026, 2, 1)])

    def test_partial_then_full_payment_and_no_overpayment(self):
        self.assertEqual(self.pay(40000).status_code, 302)
        self.assertEqual(self.pay(70000).status_code, 200)
        self.assertEqual(self.pay(60000).status_code, 302)
        self.assertEqual(self.pay(1).status_code, 200)
        payment = RentPayment.objects.get()
        self.assertEqual(payment.amount_paid, 100000)
        response = self.client.get(reverse("agence-quittance", args=[payment.pk]))
        self.assertContains(response, "Quittance de loyer")
        self.assertContains(response, "Cent mille francs CFA")

    def test_receipt_send_redirects_to_whatsapp(self):
        self.pay(100000)
        payment = RentPayment.objects.get()
        response = self.client.post(reverse("agence-quittance-envoyer", args=[payment.pk]))
        self.assertTrue(response["Location"].startswith("https://wa.me/22670123456?text="))

    def test_csv_neutralises_formulas(self):
        Lease.objects.filter(pk=self.lease.pk).update(tenant_name="=HYPERLINK(1)")
        response = self.client.get(reverse("agence-paiements-export") + "?mois=2026-01")
        self.assertIn("'=HYPERLINK(1)", response.content.decode("utf-8-sig"))

    def test_ending_a_lease_frees_the_property(self):
        Proprietes.objects.filter(pk=self.listing.pk).update(disponibilite="loue")
        self.client.post(reverse("agence-bail-fin", args=[self.lease.pk]))
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.disponibilite, "disponible")


class WordsTests(TestCase):
    def test_amounts_in_french(self):
        cases = {
            0: "zéro", 21: "vingt et un", 71: "soixante et onze", 80: "quatre-vingts",
            81: "quatre-vingt-un", 91: "quatre-vingt-onze", 200: "deux cents",
            201: "deux cent un", 1000: "mille", 80000: "quatre-vingt mille",
            200000: "deux cent mille", 300000: "trois cent mille",
            1250000: "un million deux cent cinquante mille",
        }
        for number, words in cases.items():
            with self.subTest(number=number):
                self.assertEqual(services.number_to_words(number), words)
        self.assertEqual(services.amount_in_words(2000000), "Deux millions de francs CFA")
