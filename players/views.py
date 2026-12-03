from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib.auth import login, logout
from django.contrib.auth.forms import UserCreationForm
from django.views.decorators.http import require_POST
from django import forms
from django.utils import timezone
from django.http import HttpResponse
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
import requests
from io import BytesIO

from .models import (
    Pitch,
    PlayerProfile,
    Post,
    PostLike,
    PostComment,
    Club,
    Fixture,
    Referee,
    Tournament,
    Squad,
    SiteSettings,
)


# PLAYER PROFILE FORM
class PlayerProfileForm(forms.ModelForm):
    class Meta:
        model = PlayerProfile
        fields = [
            'full_name', 'role', 'age', 'position', 'preferred_foot',
            'height', 'phone_number', 'religion', 'state_of_origin',
            'bio', 'current_pitch', 'club', 'goals_scored', 'appearances',
            'profile_photo'
        ]


# SECURE POST FORM
class PostForm(forms.ModelForm):
    class Meta:
        model = Post
        fields = ['post_type', 'caption', 'image', 'video']

    def clean(self):
        cleaned_data = super().clean()
        post_type = cleaned_data.get('post_type')
        image = cleaned_data.get('image')
        video = cleaned_data.get('video')

        if post_type == 'PHOTO':
            if not image:
                self.add_error('image', 'Please upload a photo.')
            if video:
                self.add_error('video', 'Remove the video from this photo post.')

        elif post_type == 'VIDEO':
            if not video:
                self.add_error('video', 'Please upload a video.')
            if image:
                self.add_error('image', 'Remove the photo from this video post.')

        return cleaned_data


# HOME PAGE
def home(request):
    pitches = Pitch.objects.all()

    home_posts = Post.objects.select_related(
        'author', 'author__user'
    ).prefetch_related(
        'likes', 'comments__user'
    ).order_by('-created_at')[:6]

    liked_post_ids = set()
    if request.user.is_authenticated:
        liked_post_ids = set(
            PostLike.objects.filter(
                user=request.user,
                post__in=home_posts
            ).values_list('post_id', flat=True)
        )

    total_players = PlayerProfile.objects.filter(role='PLAYER').count()
    total_coaches = PlayerProfile.objects.exclude(role='PLAYER').count()
    total_clubs = Club.objects.count()
    total_pitches = Pitch.objects.count()

    featured_players = PlayerProfile.objects.filter(
        role='PLAYER'
    ).order_by('-id')[:4]

    upcoming_home_fixtures = Fixture.objects.filter(
        status='UPCOMING',
        match_date__gte=timezone.localdate()
    ).select_related(
        'home_club', 'away_club'
    ).order_by('match_date', 'match_time')[:4]

    recent_home_results = Fixture.objects.filter(
        status='COMPLETED'
    ).select_related(
        'home_club', 'away_club'
    ).order_by('-match_date', '-match_time')[:4]

    return render(request, 'players/home.html', {
        'pitches': pitches,
        'home_posts': home_posts,
        'liked_post_ids': liked_post_ids,
        'total_players': total_players,
        'total_coaches': total_coaches,
        'total_clubs': total_clubs,
        'total_pitches': total_pitches,
        'featured_players': featured_players,
        'upcoming_home_fixtures': upcoming_home_fixtures,
        'recent_home_results': recent_home_results,
    })


# LIKE / UNLIKE
@login_required
@require_POST
def post_like(request, post_id):
    post = get_object_or_404(Post, id=post_id)
    existing_like = PostLike.objects.filter(
        post=post,
        user=request.user
    )

    if existing_like.exists():
        existing_like.delete()
    else:
        PostLike.objects.get_or_create(
            post=post,
            user=request.user
        )

    return redirect('home')


# COMMENT
@login_required
@require_POST
def post_comment(request, post_id):
    post = get_object_or_404(Post, id=post_id)
    comment_text = request.POST.get('text', '').strip()

    if comment_text and len(comment_text) <= 1000:
        PostComment.objects.create(
            post=post,
            user=request.user,
            text=comment_text
        )

    return redirect('home')


# FIXTURES
def fixture_list(request):
    upcoming_fixtures = Fixture.objects.filter(
        status='UPCOMING'
    ).select_related(
        'home_club',
        'away_club'
    )

    completed_fixtures = Fixture.objects.filter(
        status='COMPLETED'
    ).select_related(
        'home_club',
        'away_club'
    ).prefetch_related(
        'events__player',
        'events__assisted_by'
    )

    other_fixtures = Fixture.objects.filter(
        status__in=['POSTPONED', 'CANCELLED']
    ).select_related(
        'home_club',
        'away_club'
    )

    return render(request, 'players/fixture_list.html', {
        'upcoming_fixtures': upcoming_fixtures,
        'completed_fixtures': completed_fixtures,
        'other_fixtures': other_fixtures,
    })


# PLAYER SEARCH
def player_search(request):
    players = PlayerProfile.objects.filter(
        role='PLAYER'
    ).order_by('full_name')

    search_query = request.GET.get('q', '').strip()

    if search_query:
        players = players.filter(
            full_name__icontains=search_query
        )

    position = request.GET.get('position', '')
    if position:
        players = players.filter(position=position)

    foot = request.GET.get('foot', '')
    if foot:
        players = players.filter(preferred_foot__iexact=foot)

    min_age = request.GET.get('min_age', '')
    if min_age.isdigit():
        players = players.filter(age__gte=int(min_age))

    max_age = request.GET.get('max_age', '')
    if max_age.isdigit():
        players = players.filter(age__lte=int(max_age))

    return render(request, 'players/player_search.html', {
        'players': players,
        'search_query': search_query,
        'selected_position': position,
        'selected_foot': foot,
        'min_age': min_age,
        'max_age': max_age,
    })


# CLUBS
def club_list(request):
    clubs = Club.objects.all().order_by('name')
    return render(request, 'players/club_list.html', {'clubs': clubs})


def club_detail(request, club_id):
    club = get_object_or_404(Club, id=club_id)
    members = club.members.all().order_by('full_name')

    players = members.filter(role='PLAYER')
    coaches = members.exclude(role='PLAYER')
    fans = members.filter(role='FAN')

    return render(request, 'players/club_detail.html', {
        'club': club,
        'players': players,
        'coaches': coaches,
        'fans': fans,
    })


# PITCH
def pitch_detail(request, pitch_id):
    pitch = get_object_or_404(Pitch, id=pitch_id)
    players = pitch.players.all()

    return render(request, 'players/pitch_detail.html', {
        'pitch': pitch,
        'players': players
    })


# PLAYER DETAIL
def player_detail(request, player_id):
    player = get_object_or_404(PlayerProfile, id=player_id)

    return render(request, 'players/player_detail.html', {
        'player': player
    })


# REGISTER
def register(request):
    settings = SiteSettings.objects.first()

    if settings and not settings.registration_open:
        return render(request, 'players/register.html', {
            'registration_closed': True
        })

    if request.user.is_authenticated:
        return redirect('home')

    if request.method == 'POST':
        form = UserCreationForm(request.POST)

        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect('create_profile')
    else:
        form = UserCreationForm()

    return render(request, 'players/register.html', {
        'form': form
    })


# CREATE PROFILE
@login_required
def create_profile(request):
    if hasattr(request.user, 'playerprofile'):
        return redirect('edit_profile')

    if request.method == 'POST':
        form = PlayerProfileForm(request.POST, request.FILES)

        if form.is_valid():
            profile = form.save(commit=False)
            profile.user = request.user
            profile.save()
            return redirect('home')
    else:
        form = PlayerProfileForm()

    return render(request, 'players/create_profile.html', {
        'form': form
    })


# EDIT PROFILE
@login_required
def edit_profile(request):
    profile = get_object_or_404(
        PlayerProfile,
        user=request.user
    )

    if request.method == 'POST':
        form = PlayerProfileForm(
            request.POST,
            request.FILES,
            instance=profile
        )

        if form.is_valid():
            form.save()
            return redirect(
                'player_detail',
                player_id=profile.id
            )
    else:
        form = PlayerProfileForm(instance=profile)

    return render(request, 'players/create_profile.html', {
        'form': form,
        'editing': True
    })


# CREATE POST
@login_required
def create_post(request):
    if not hasattr(request.user, 'playerprofile'):
        return redirect('create_profile')

    if request.method == 'POST':
        form = PostForm(request.POST, request.FILES)

        if form.is_valid():
            post = form.save(commit=False)
            post.author = request.user.playerprofile
            post.save()

            return redirect(
                'player_detail',
                player_id=request.user.playerprofile.id
            )
    else:
        form = PostForm()

    return render(request, 'players/create_post.html', {
        'form': form
    })


# LOGOUT
@login_required
@require_POST
def logout_view(request):
    logout(request)
    return redirect('home')


# REFEREE FORM
class RefereeForm(forms.ModelForm):
    class Meta:
        model = Referee
        fields = [
            'full_name',
            'phone_number',
            'level',
            'bio',
            'profile_photo'
        ]


# BECOME REFEREE
@login_required
def become_referee(request):
    if hasattr(request.user, 'referee'):
        return redirect('home')

    if request.method == 'POST':
        form = RefereeForm(request.POST, request.FILES)

        if form.is_valid():
            referee = form.save(commit=False)
            referee.user = request.user
            referee.save()
            return redirect('home')
    else:
        form = RefereeForm()

    return render(request, 'players/become_referee.html', {
        'form': form
    })


# REFEREE LIST
def referee_list(request):
    referees = Referee.objects.all().order_by('full_name')

    return render(request, 'players/referee_list.html', {
        'referees': referees
    })


# DOWNLOAD CLUB PLAYERS PDF
def download_club_players(request, club_id):
    club = get_object_or_404(Club, id=club_id)
    players = club.members.filter(
        role='PLAYER'
    ).order_by('full_name')

    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = (
        f'attachment; filename="{club.name}_players.pdf"'
    )

    p = canvas.Canvas(response, pagesize=A4)
    width, height = A4

    p.setFont("Helvetica-Bold", 16)
    p.drawString(
        50,
        height - 50,
        f"{club.name} - Registered Players"
    )

    y = height - 100

    for player in players:
        if player.profile_photo:
            try:
                img_url = player.profile_photo.url
                img_response = requests.get(img_url, timeout=5)

                if img_response.status_code == 200:
                    img = ImageReader(
                        BytesIO(img_response.content)
                    )
                    p.drawImage(
                        img,
                        50,
                        y - 60,
                        width=50,
                        height=50,
                        mask='auto'
                    )
            except Exception:
                pass

        p.setFont("Helvetica-Bold", 11)
        p.drawString(110, y - 20, player.full_name)

        p.setFont("Helvetica", 10)
        p.drawString(
            110,
            y - 35,
            player.get_position_display()
        )

        y -= 70

        if y < 100:
            p.showPage()
            y = height - 50

    p.showPage()
    p.save()

    return response


# SUBMIT SQUAD
@login_required
def submit_squad(request, tournament_id):
    tournament = get_object_or_404(
        Tournament,
        id=tournament_id
    )

    if (
        not hasattr(request.user, 'playerprofile')
        or not request.user.playerprofile.club
    ):
        return redirect('home')

    club = request.user.playerprofile.club

    squad, created = Squad.objects.get_or_create(
        tournament=tournament,
        club=club
    )

    if request.method == 'POST':
        player_ids = request.POST.getlist('players')
        squad.players.set(player_ids)
        return redirect('home')

    players = club.members.filter(role='PLAYER')

    return render(request, 'players/submit_squad.html', {
        'tournament': tournament,
        'club': club,
        'players': players,
        'squad': squad,
    })


# TOURNAMENT LIST
def tournament_list(request):
    tournaments = Tournament.objects.all().order_by('-start_date')

    return render(request, 'players/tournament_list.html', {
        'tournaments': tournaments
    })


# TOURNAMENT SQUADS
def tournament_squads(request, tournament_id):
    tournament = get_object_or_404(
        Tournament,
        id=tournament_id
    )

    squads = tournament.squads.all().select_related('club')

    return render(request, 'players/tournament_squads.html', {
        'tournament': tournament,
        'squads': squads,
    })


# DOWNLOAD SQUAD PDF
def download_squad(request, squad_id):
    from django.http import HttpResponse
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from io import BytesIO
    from PIL import Image
    import requests

    squad = get_object_or_404(Squad, id=squad_id)
    players = squad.players.all().order_by('full_name')

    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{squad.club.name}_squad.pdf"'

    p = canvas.Canvas(response, pagesize=A4)
    width, height = A4

    # Title
    p.setFont("Helvetica-Bold", 16)
    p.drawString(50, height - 45, f"{squad.club.name}")
    p.setFont("Helvetica", 11)
    p.drawString(50, height - 65, f"{squad.tournament.name}  |  Players: {players.count()}")

    y = height - 100

    for index, player in enumerate(players, start=1):
        # Try to load a small safe photo
        photo_drawn = False
        if player.profile_photo:
            try:
                img_url = player.profile_photo.url
                r = requests.get(img_url, timeout=6)
                if r.status_code == 200:
                    img = Image.open(BytesIO(r.content))
                    img = img.convert("RGB")          # Make safe
                    img.thumbnail((70, 70))            # Make small
                    img_buffer = BytesIO()
                    img.save(img_buffer, format="JPEG", quality=70)
                    img_buffer.seek(0)

                    p.drawImage(ImageReader(img_buffer), 50, y - 55, width=55, height=55)
                    photo_drawn = True
            except Exception:
                pass   # If photo fails, just continue without it

        # Text position depends on whether photo was drawn
        text_x = 120 if photo_drawn else 50

        p.setFont("Helvetica-Bold", 11)
        p.drawString(text_x, y - 15, f"{index}. {player.full_name}")

        p.setFont("Helvetica", 10)
        p.drawString(text_x, y - 32, f"Position: {player.get_position_display()}")

        y -= 75

        if y < 90:
            p.showPage()
            y = height - 50

    p.showPage()
    p.save()
    return response

def talent_showcase(request):
    players = PlayerProfile.objects.filter(
        role='PLAYER',
        is_featured=True
    ).select_related('club').order_by('full_name')
    
    return render(request, 'players/talent_showcase.html', {
        'players': players
    })

from django.contrib.auth.models import User
from django.http import HttpResponse

def create_admin(request):
    if User.objects.filter(username='admin').exists():
        return HttpResponse("Admin already exists.")
    
    User.objects.create_superuser(
        username='admin',
        email='admin@example.com',
        password='admin12345'
    )
    return HttpResponse("Superuser created successfully!<br>Username: admin<br>Password: admin12345")