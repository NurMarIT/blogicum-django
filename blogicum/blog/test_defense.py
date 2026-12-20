import secrets
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.tokens import default_token_generator
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlsafe_base64_encode

from .forms import PostForm
from .management.commands.seed_demo import landscape
from .models import Category, Comment, Location, Post, User
from .views import posts_for, published_posts


class DefenseTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user(username='alice.photo')
        self.reader = User.objects.create_user(username='reader')
        self.category = Category.objects.create(slug='news', title='Новости')
        self.post = Post.objects.create(
            title='День', text='Текст', author=self.author,
            category=self.category, pub_date=timezone.now(),
        )
        self.detail = reverse('blog:post_detail', args=[self.post.pk])
        self.profile = reverse('blog:profile', args=[self.author.username])

    def test_form_and_owner(self):
        self.assertEqual(set(PostForm().fields), {
            'is_published', 'title', 'text', 'category', 'location',
            'pub_date', 'image',
        })
        self.client.force_login(self.author)
        data = {
            'title': 'Тетрадь', 'text': 'Заметки', 'author': self.reader.pk,
            'category': self.category.pk, 'pub_date': '2030-01-01T10:20',
        }
        response = self.client.post(reverse('blog:create_post'), data)
        self.assertRedirects(response, self.profile)
        post = self.author.posts.latest('pk')
        self.assertFalse(post.is_published)
        self.assertEqual(timezone.localtime(post.pub_date).hour, 10)
        data['is_published'] = 'on'
        response = self.client.post(
            reverse('blog:edit_post', args=[post.pk]), data,
        )
        self.assertRedirects(
            response, reverse('blog:post_detail', args=[post.pk]),
        )
        post.refresh_from_db()
        self.assertTrue(post.is_published)

    def test_schedule_boundary(self):
        date = self.post.pub_date
        with patch('blog.views.timezone.now', return_value=date - timedelta(
            seconds=1
        )):
            self.assertFalse(published_posts().exists())
        with patch('blog.views.timezone.now', return_value=date):
            self.assertTrue(published_posts().exists())

    def test_hidden_post_and_image(self):
        with TemporaryDirectory() as folder, self.settings(MEDIA_ROOT=folder):
            self.post.is_published = False
            self.post.image = landscape(1)
            self.post.save()
            for user in (None, self.reader, self.author):
                if user:
                    self.client.force_login(user)
                expected = 200 if user == self.author else 404
                for url in (self.detail, self.post.image.url):
                    response = self.client.get(url)
                    self.assertEqual(response.status_code, expected)
                page = self.client.get(self.profile).context['page_obj']
                self.assertEqual(len(page), int(user == self.author))

    def test_category_and_location_deleted(self):
        place = Location.objects.create(name='Тверь')
        self.post.location = place
        self.post.save()
        place.delete()
        self.category.delete()
        self.post.refresh_from_db()
        self.assertIsNone(self.post.category)
        self.assertIsNone(self.post.location)
        self.assertEqual(self.client.get(self.detail).status_code, 404)
        self.client.force_login(self.author)
        for url in (self.detail, self.profile):
            self.assertContains(self.client.get(url), self.post.title)

    def test_counts_and_order(self):
        newer = Post.objects.create(
            title='Вечер', author=self.author, category=self.category,
            pub_date=self.post.pub_date,
        )
        for text in ('Раз', 'Два'):
            self.post.comments.create(text=text, author=self.reader)
        self.assertEqual(
            [(p.pk, p.comment_count) for p in posts_for()],
            [(newer.pk, 0), (self.post.pk, 2)],
        )
        for url in (reverse('blog:index'), self.profile,
                    reverse('blog:category_posts', args=[self.category.slug])):
            self.assertContains(self.client.get(url), 'Комментарии (2)')
        self.post.delete()
        self.assertFalse(Comment.objects.exists())

    def test_comment_must_match_post(self):
        other = Post.objects.create(
            title='Другое', author=self.author, category=self.category,
            pub_date=timezone.now(),
        )
        note = self.post.comments.create(text='Раз', author=self.reader)
        self.client.force_login(self.reader)
        for name in ('blog:edit_comment', 'blog:delete_comment'):
            url = reverse(name, args=[other.pk, note.pk])
            self.assertEqual(self.client.post(url).status_code, 404)
        self.assertTrue(self.post.comments.exists())

    def test_registration_login_and_change(self):
        password = secrets.token_urlsafe(16)
        response = self.client.post(reverse('registration'), {
            'username': 'new.user', 'password1': password,
            'password2': password,
        })
        self.assertRedirects(response, reverse('login'))
        response = self.client.post(reverse('login'), {
            'username': 'new.user', 'password': password,
        })
        self.assertRedirects(response, reverse('blog:index'))
        new = secrets.token_urlsafe(16)
        response = self.client.post(reverse('password_change'), {
            'old_password': password, 'new_password1': new,
            'new_password2': new,
        })
        self.assertRedirects(response, reverse('password_change_done'))
        self.assertTemplateUsed(
            self.client.post(reverse('logout')),
            'registration/logged_out.html',
        )

    def test_password_reset_file(self):
        User.objects.create_user(
            username='mail', email='mail@example.org',
            password=secrets.token_urlsafe(16),
        )
        with TemporaryDirectory() as folder, self.settings(
            EMAIL_BACKEND='django.core.mail.backends.filebased.EmailBackend',
            EMAIL_FILE_PATH=folder,
        ):
            response = self.client.post(reverse('password_reset'), {
                'email': 'mail@example.org',
            })
            self.assertRedirects(response, reverse('password_reset_done'))
            message, = Path(folder).glob('*.log')
            self.assertIn('mail@example.org', message.read_text())
            user = User.objects.get(username='mail')
            token = default_token_generator.make_token(user)
            uid = urlsafe_base64_encode(str(user.pk).encode())
            confirm = reverse('password_reset_confirm', args=[uid, token])
            response = self.client.get(confirm, follow=True)
            self.assertTrue(response.context['validlink'])
            new = secrets.token_urlsafe(16)
            reset = response.redirect_chain[-1][0]
            response = self.client.post(reset, {
                'new_password1': new, 'new_password2': new,
            })
            self.assertRedirects(response, reverse('password_reset_complete'))
            self.assertTrue(self.client.login(username='mail', password=new))

    def test_error_pages(self):
        response = Client(enforce_csrf_checks=True).post(reverse('login'))
        self.assertContains(response, 'Ошибка CSRF', status_code=403)
        with patch('blog.views.posts_for', side_effect=RuntimeError):
            response = Client(raise_request_exception=False).get(
                reverse('blog:index')
            )
        self.assertContains(response, 'Ошибка сервера', status_code=500)

    def test_admin_and_guest(self):
        for model in (Category, Location, Post, Comment):
            self.assertTrue(admin.site.is_registered(model))
        self.assertIsInstance(admin.site.get_model_admin(User), UserAdmin)
        self.client.force_login(self.reader)
        for name in ('admin:blog_category_add', 'admin:blog_location_add'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 302)

    def test_hidden_category_and_future_post(self):
        for hidden_category in (False, True):
            self.category.is_published = not hidden_category
            self.category.save()
            days = -1 if hidden_category else 1
            self.post.pub_date = timezone.now() + timedelta(days=days)
            self.post.save()
            add = reverse('blog:add_comment', args=[self.post.pk])
            category = reverse(
                'blog:category_posts', args=[self.category.slug],
            )
            for user in (None, self.reader, self.author):
                self.client.logout()
                if user:
                    self.client.force_login(user)
                owner = user == self.author
                detail = self.client.get(self.detail)
                self.assertEqual(detail.status_code, 200 if owner else 404)
                self.assertEqual(
                    len(self.client.get(self.profile).context['page_obj']),
                    int(owner),
                )
                self.assertNotContains(
                    self.client.get(reverse('blog:index')), self.post.title,
                )
                page = self.client.get(category)
                expected = 404 if hidden_category else 200
                self.assertEqual(page.status_code, expected)
                if not hidden_category:
                    self.assertNotContains(page, self.post.title)
                if user == self.reader:
                    response = self.client.post(add, {'text': 'Ответ'})
                    self.assertEqual(response.status_code, 404)
                    self.assertFalse(self.post.comments.exists())

    def test_other_user_cannot_change_content(self):
        note = self.post.comments.create(author=self.author, text='Ответ')
        self.client.force_login(self.reader)
        for action in ('edit', 'delete'):
            for model, args in (
                ('post', [self.post.pk]),
                ('comment', [self.post.pk, note.pk]),
            ):
                url = reverse(f'blog:{action}_{model}', args=args)
                self.assertRedirects(self.client.get(url), self.detail)
                response = self.client.post(url, {'text': 'Подмена'})
                self.assertRedirects(response, self.detail)
        self.post.refresh_from_db()
        note.refresh_from_db()
        self.assertEqual(note.text, 'Ответ')
        self.assertEqual(self.post.text, 'Текст')
