"""Render untrusted chat Markdown with disabled raw HTML and an HTML allowlist."""
from html import escape
from django import template
from django.utils.safestring import mark_safe
from markdown_it import MarkdownIt
import nh3

register = template.Library()
_parser = MarkdownIt('commonmark', {'html': False, 'breaks': True}).enable(['table', 'strikethrough'])


def _image_as_text(tokens, index, options, env):
    # Chat answers must not load third-party tracking pixels or remote images.
    return escape(tokens[index].content)


_parser.renderer.rules['image'] = _image_as_text
_cleaner = nh3.Cleaner(
    tags={'p', 'br', 'strong', 'em', 's', 'blockquote', 'ul', 'ol', 'li',
          'pre', 'code', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'hr',
          'table', 'thead', 'tbody', 'tr', 'th', 'td', 'a'},
    attributes={'a': {'href', 'title'}, 'ol': {'start'}},
    url_schemes={'http', 'https', 'mailto'}, link_rel='noopener noreferrer nofollow',
    set_tag_attribute_values={'a': {'target': '_blank'}},
)


def _safe_tokens(tokens):
    rendered = _parser.renderer.render(tokens, _parser.options, {})
    clean = _cleaner.clean(rendered)
    clean = clean.replace('<table>', '<div class="markdown-table" role="region" aria-label="강의 자료 표" tabindex="0"><table>')
    return clean.replace('</table>', '</table></div>')


def _heading(tokens, index):
    token = tokens[index]
    if token.type == 'heading_open' and token.level == 0 and index + 1 < len(tokens):
        return int(token.tag[1:]), tokens[index + 1].content
    return None


def _learner_html(tokens):
    import re
    steps = [i for i in range(len(tokens)) if (heading := _heading(tokens, i))
             and heading[0] >= 3 and re.match(r'^\d+[.)]\s', heading[1])]
    output = _safe_tokens(tokens[:steps[0]]) if steps else _safe_tokens(tokens)
    for position, start in enumerate(steps):
        end = steps[position + 1] if position + 1 < len(steps) else len(tokens)
        output += '<section class="learner-step">' + _safe_tokens(tokens[start:end]) + '</section>'
    return '<section class="learner-worksheet">' + output + '</section>'


@register.filter
def chat_markdown(value):
    tokens = _parser.parse(str(value or ''))
    start, level, learner = 0, 0, False
    output = ''
    for index in range(len(tokens)):
        heading = _heading(tokens, index)
        if not heading:
            continue
        depth, title = heading
        is_learner = '실습지' in title and '강사' not in title
        if is_learner or (learner and depth <= level):
            output += _learner_html(tokens[start:index]) if learner else _safe_tokens(tokens[start:index])
            start, level, learner = index, depth, is_learner
    output += _learner_html(tokens[start:]) if learner else _safe_tokens(tokens[start:])
    return mark_safe(output)
