from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.static import serve

from .forms import CommentForm, PostForm, ProfileForm
from .models import Category, Post

User = get_user_model()
PAGE_SIZE = 10


def published_posts(posts=None):
    if posts is None:
        posts = Post.objects.all()
    return posts.filter(
        is_published=True,
        category__is_published=True,
        pub_date__lte=timezone.now(),
    )


def posts_for(posts=None, published_only=True):
    if published_only:
        posts = published_posts(posts)
    elif posts is None:
        posts = Post.objects.all()
    return (
        posts.select_related('author', 'category', 'location')
        .annotate(comment_count=Count('comments'))
        .order_by(*Post._meta.ordering)
    )


def page(request, posts):
    return Paginator(posts, PAGE_SIZE).get_page(request.GET.get('page'))


def index(request):
    return render(request, 'blog/index.html', {
        'page_obj': page(request, posts_for()),
    })


def category_posts(request, category_slug):
    if not category_slug:
        return redirect('blog:index')
    category = get_object_or_404(
        Category, slug=category_slug, is_published=True,
    )
    return render(request, 'blog/category.html', {
        'category': category,
        'page_obj': page(request, posts_for(category.posts.all())),
    })


def profile(request, username):
    user = get_object_or_404(User, username=username)
    posts = posts_for(user.posts.all(), published_only=request.user != user)
    return render(request, 'blog/profile.html', {
        'profile': user,
        'page_obj': page(request, posts),
    })


@login_required
def edit_profile(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if form.is_valid():
        user = form.save()
        return redirect('blog:profile', username=user.username)
    return render(request, 'blog/user.html', {'form': form})


def available_posts(user):
    posts = published_posts()
    if user.is_authenticated:
        posts = posts | user.posts.all()
    return posts


def post_image(request, filename):
    post = get_object_or_404(available_posts(request.user), image=filename)
    return serve(request, post.image.name, document_root=settings.MEDIA_ROOT)


def show_post(request, post, form):
    return render(request, 'blog/detail.html', {
        'post': post,
        'form': form,
        'comments': post.comments.select_related('author'),
    })


def post_detail(request, post_id):
    post = get_object_or_404(Post, pk=post_id)
    if post.author_id != request.user.pk:
        post = get_object_or_404(published_posts(), pk=post_id)
    return show_post(request, post, CommentForm())


def post_editor(request, post=None):
    form = PostForm(
        request.POST or None,
        files=request.FILES or None,
        instance=post,
    )
    if form.is_valid():
        form.instance.author = request.user
        saved = form.save()
        if post is None:
            return redirect('blog:profile', username=request.user.username)
        return redirect('blog:post_detail', post_id=saved.pk)
    return render(request, 'blog/create.html', {'form': form, 'post': post})


@login_required
def create_post(request):
    return post_editor(request)


@login_required
def edit_post(request, post_id):
    post = get_object_or_404(Post, pk=post_id)
    if post.author_id != request.user.pk:
        return redirect('blog:post_detail', post_id=post_id)
    return post_editor(request, post)


@login_required
def delete_post(request, post_id):
    post = get_object_or_404(Post, pk=post_id)
    if post.author_id != request.user.pk:
        return redirect('blog:post_detail', post_id=post_id)
    if request.method == 'POST':
        post.delete()
        return redirect('blog:index')
    return render(request, 'blog/create.html', {
        'post': post, 'form': PostForm(instance=post),
    })


@login_required
@require_POST
def add_comment(request, post_id):
    post = get_object_or_404(available_posts(request.user), pk=post_id)
    form = CommentForm(request.POST)
    if not form.is_valid():
        return show_post(request, post, form)
    form.instance.post = post
    form.instance.author = request.user
    form.save()
    return redirect('blog:post_detail', post_id=post_id)


@login_required
def edit_comment(request, post_id, comment_id):
    post = get_object_or_404(available_posts(request.user), pk=post_id)
    comment = get_object_or_404(post.comments, pk=comment_id)
    if comment.author_id != request.user.pk:
        return redirect('blog:post_detail', post_id=post_id)
    form = CommentForm(request.POST or None, instance=comment)
    if form.is_valid():
        form.save()
        return redirect('blog:post_detail', post_id=post_id)
    return render(request, 'blog/comment.html', {
        'comment': comment, 'form': form,
    })


@login_required
def delete_comment(request, post_id, comment_id):
    post = get_object_or_404(available_posts(request.user), pk=post_id)
    comment = get_object_or_404(post.comments, pk=comment_id)
    if comment.author_id != request.user.pk:
        return redirect('blog:post_detail', post_id=post_id)
    if request.method == 'POST':
        comment.delete()
        return redirect('blog:post_detail', post_id=post_id)
    return render(request, 'blog/comment.html', {'comment': comment})
