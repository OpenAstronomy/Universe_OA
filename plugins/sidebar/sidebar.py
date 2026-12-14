from nikola.plugin_categories import ConfigPlugin

from collections import OrderedDict
import datetime
import html
import os
import pytz
import re

# Matches the file names written by grab.py: YYYYMMDD_HHMM_<github handle>.rst
HANDLE_RE = re.compile(r"^\d{8}_\d{4}_(?P<handle>.+?)\.\w+$")

# Display information for every state a reporting window can be in.
WINDOW_STATES = {
    "done": "Posted",
    "missed": "No post",
    "open": "Current period",
    "upcoming": "Upcoming",
}


def _short_date(d):
    return f"{d:%b} {d.day}"


def _ago(d, now):
    days = (now - d).days
    if days <= 0:
        return "today"
    if days == 1:
        return "yesterday"
    if days < 14:
        return f"{days} days ago"
    if days < 60:
        return f"{days // 7} weeks ago"
    return f"on {_short_date(d)}, {d.year}"


def _initials(name):
    parts = [p for p in re.split(r"[\s_\-.]+", name) if p]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


# Have to inherit Task to be a task plugin
class Sidebar(ConfigPlugin):
    """Contributors tracker shown at the top of the pages."""

    name = "sidebar"
    dates = {}
    def set_site(self, site):
        site.scan_posts()
        # NAVIGATION_LINKS is a TranslatableSetting, values is an actual dict
        author_lists = dict()
        for post in site.posts:
            author = post.author()
            datepost = post.date
            team = post.tags[0]
            text = post.text()
            if author not in author_lists.keys():
                author_lists[author] = {'date': datepost, 'dates': [datepost]}
            else:
                if datepost > author_lists[author]['date']:
                    author_lists[author] = {'date':{datepost}}
                author_lists[author]['dates'].append(datepost)
            author_lists[author]['team'] = team
            # GitHub handle, used only to show the contributor's avatar.
            handle = HANDLE_RE.match(os.path.basename(post.source_path))
            author_lists[author].setdefault('handle', handle.group('handle') if handle else None)
            post_link = post.meta['en']['link']
            if ("medium" in post_link and "@" in post_link) or "dev.to" in post_link:
                usertag = '\@' if 'medium' in post_link else ''
                regex_url = f"(?P<url>https?://[^\s+/\s+/]+\/{usertag}\w+(\.\w+)?)"
            else:
                regex_url = "(?P<url>https?://[^\s/]+(/blog/)?)" # adds an optional blog as some have it as a different repository
            try:
                author_lists[author]['url'] = re.search(regex_url, post_link).group("url")
            except AttributeError:
                # Some medium bloggers subgrouping their posts, skipping those for now
                author_lists[author]['url'] = None
        author_lists = OrderedDict(sorted(author_lists.items(), key=lambda t: str.lower(t[0])))

        # Numbers shown in the front page header.
        site._GLOBAL_CONTEXT['universe_stats'] = {
            'posts': len(site.posts),
            'contributors': len(author_lists),
            'organisations': len({a['team'] for a in author_lists.values()}),
            'since': min((p.date.year for p in site.posts), default=None),
        }

        def render_window(state, st, en):
            label = f"{_short_date(st)} to {_short_date(en)}: {WINDOW_STATES[state]}"
            return (f'<li class="oa-win is-{state}" title="{label}">'
                    f'<span class="sr-only">{label}</span></li>')

        def render_avatar(author, info, image):
            initials = html.escape(_initials(author))
            avatar = (f'<span class="oa-avatar" aria-hidden="true">'
                      f'<span class="oa-avatar-initials">{initials}</span>')
            if info.get('handle'):
                avatar += (f'<img class="oa-avatar-img" src="https://github.com/{html.escape(info["handle"])}.png?size=96" '
                           f'alt="" loading="lazy" onerror="this.remove()">')
            logo = image.get(info['team'])
            if logo:
                avatar += f'<img class="oa-avatar-org" src="{logo}" alt="" loading="lazy" onerror="this.remove()">'
            return avatar + '</span>'

        def html_bit(authors, site=None, context=None):
            utc = pytz.UTC
            now = datetime.datetime.utcnow().replace(tzinfo=utc)
            now_2w = datetime.datetime.utcnow() - datetime.timedelta(weeks=2)
            now_2w = now_2w.replace(tzinfo=utc)
            this_year = datetime.datetime.utcnow().year
            image = site.config["LOGOS"]
            dates = site.config["DATES"].get(this_year)

            date_ranges = [ (datetime.datetime.combine(x["start"], datetime.datetime.min.time()).replace(tzinfo=utc),
                             (datetime.datetime.combine(x["end"], datetime.datetime.min.time()).replace(tzinfo=utc)))  for x in dates]
            if not date_ranges:
                return ''
            season_start, season_end = date_ranges[0][0], date_ranges[-1][1]

            cards = []
            season_posts = covered = slots = 0
            for author in authors.keys():
                if authors[author]['date'].year < this_year:
                    continue
                if author == 'rkiman':
                    continue
                info = authors[author]

                # Same rules as before: a period is done when there is a post
                # inside it, open while it is running, upcoming before it starts.
                windows = []
                for st, en in date_ranges:
                    if now < st:
                        state = "upcoming"
                    else:
                        anydate = any(filter(lambda x: st < x <= en, info['dates']))
                        if anydate:
                            state = "done"
                        elif st < now < en:
                            state = "open"
                        else:
                            state = "missed"
                    windows.append((state, st, en))

                done = sum(1 for w in windows if w[0] == "done")
                total = len(windows)
                last_post = info['date']
                season_posts += sum(1 for d in info['dates'] if d.year == this_year)
                covered += done
                slots += sum(1 for w in windows if w[0] != "upcoming")

                # Instead of painting the name red, say what is going on.
                if now < season_start:
                    status, pill = "upcoming", "Starts soon"
                    note = f"First period starts {_short_date(season_start)}"
                elif now > season_end:
                    if done == total:
                        status, pill = "perfect", "Posted every period"
                    else:
                        status, pill = "complete", None
                    note = f"Last post {_short_date(last_post)}"
                elif last_post < now_2w:
                    status, pill = "due", "Post due"
                    note = f"Last post {_ago(last_post, now)}"
                else:
                    status, pill = "ontrack", "Up to date"
                    note = f"Last post {_ago(last_post, now)}"

                name = html.escape(author)
                last_title = f"Last post: {last_post:%Y-%m-%d %H:%M}"
                if info['url']:
                    name_html = (f'<a class="oa-ck-name" href="{html.escape(info["url"])}" '
                                 f'title="{last_title}" rel="noopener">{name}<span class="oa-ext" aria-hidden="true">↗</span></a>')
                else:
                    name_html = f'<span class="oa-ck-name" title="{last_title}">{name}</span>'

                count = (f'<div class="oa-ck-count" title="{done} of {total} blogs posted">'
                         f'<strong>{done}</strong>/{total}<small>blogs</small></div>')
                pill_html = f'<span class="oa-pill is-{status}">{pill}</span>' if pill else ''

                cards.append(f'''
<article class="oa-ck-card is-{status}">
  <header class="oa-ck-head">
    {render_avatar(author, info, image)}
    <div class="oa-ck-id">
      {name_html}
      <span class="oa-ck-team">{html.escape(info['team'])}</span>
    </div>
    {count}
  </header>
  <ol class="oa-track" aria-label="Reporting periods for {name}">
    {''.join(render_window(*w) for w in windows)}
  </ol>
  <footer class="oa-ck-foot">
    {pill_html}
    <span class="oa-ck-note">{note}</span>
  </footer>
</article>''')

            if not cards:
                return ''

            # Timeline of the reporting periods, in the same order as the squares on the cards.
            periods = []
            for i, (st, en) in enumerate(date_ranges, 1):
                if now < st:
                    phase, extra = "upcoming", ""
                elif now > en:
                    phase, extra = "past", ""
                else:
                    phase, extra = "current", '<span class="sr-only"> (current period)</span>'
                periods.append(
                    f'<li class="oa-tl-item is-{phase}" title="Period {i}: {_short_date(st)} to {_short_date(en)}">'
                    f'<span class="oa-tl-num"><span class="oa-tl-word">Period </span>{i}{extra}</span>'
                    f'<span class="oa-tl-dates">{_short_date(st)}<span class="oa-tl-end"> to {_short_date(en)}</span></span>'
                    f'</li>')
            timeline = ''.join(periods)

            legend = ''.join(f'<li><span class="oa-win is-{key}" aria-hidden="true"></span>{label}</li>'
                             for key, label in WINDOW_STATES.items())
            body = f'''
  <div class="oa-tracker-top">
    <h2 class="oa-tracker-title">GSoC {this_year} contributors</h2>
    <p class="oa-tracker-lede">Contributors write one blog post in each reporting period. Each square on a card stands for one of these periods, in the same order.</p>
    <ol class="oa-timeline" aria-label="Reporting periods">{timeline}</ol>
  </div>
  <div class="oa-tracker-mid">
    <ul class="oa-legend">{legend}</ul>
    <ul class="oa-tracker-stats">
      <li><strong>{len(cards)}</strong> contributors</li>
      <li><strong>{season_posts}</strong> posts in {this_year}</li>
      <li><strong>{covered}/{slots}</strong> periods with a post</li>
    </ul>
  </div>
  <div class="oa-ck-grid">{''.join(cards)}</div>'''

            context = context or {}
            if 'main_index' in context.get('pagekind', []) and context.get('is_frontmost_index'):
                return f'<section class="oa-tracker" aria-label="GSoC {this_year} contributors">{body}</section>'
            # Everywhere else the tracker folds away so it doesn't push the content down.
            faces = ''.join(render_avatar(a, authors[a], image) for a in authors
                            if authors[a]['date'].year >= this_year and a != 'rkiman')
            return f'''<details class="oa-tracker is-compact">
  <summary>
    <span class="oa-faces">{faces}</span>
    <span class="oa-summary-text"><strong>GSoC {this_year} contributors</strong> <span>({len(cards)})</span></span>
    <span class="oa-summary-cta" aria-hidden="true"></span>
  </summary>{body}
</details>'''

        site.template_hooks['page_header'].append(html_bit, True, author_lists)
        super(Sidebar, self).set_site(site)
