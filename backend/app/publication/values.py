"""Conservative numeric and qualifier checks; ambiguous values never match."""
import re
from decimal import Decimal, InvalidOperation

NUMBER = re.compile(r"(?<![\w.,+\-])(?:\d{1,3}(?:[, \u00a0\u202f]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)(?![\w%]|[.,]\d)")


def number(value: str) -> Decimal:
    value = re.sub(r"[\s\u00a0\u202f]", "", value)
    if ',' in value and '.' in value:
        decimal = ',' if value.rfind(',') > value.rfind('.') else '.'
        value = value.replace('.' if decimal == ',' else ',', '').replace(decimal, '.')
    elif ',' in value:
        value = value.replace(',', '.' if len(value.rsplit(',', 1)[1]) == 2 else '')
    return Decimal(value)


def amount_in_text(amount: Decimal, text: str) -> bool:
    return any(
        number(match.group()) == amount
        and not text[:match.start()].rstrip().endswith(('-', '+', '−'))
        and not re.match(r"\s*(?:%|percent\b|per cent\b)", text[match.end():], re.I)
        for match in NUMBER.finditer(text)
    )


def same_amount(left: str, right: str) -> bool:
    try:
        return number(left) == number(right)
    except InvalidOperation:
        return False


def words(text: str) -> str:
    return ' '.join(text.casefold().replace('_', ' ').split())


CLAUSE = re.compile(r'[;:()|\n]|[.,](?!\d)')  # not the comma in 5,000
DENIED = re.compile(r'\b(?:not|no|without|excluding|excludes)\b')
LIMITED = re.compile(r'\b(?:up to|at most|max(?:imum)?|capped?|contribut\w*|towards?|helps? with|one[- ]way|half|part|partial(?:ly)?'
                     r'|differential)\b|\d ?%|^(?!.*\b(?:full|whole|entire|all)\b).*[$€£] ?\d')
# A stipend normally has a sum or a maximum; only help towards, or on top of, living costs is limited.
TOPS_UP = re.compile(r'\b(?:contribut\w*|towards?|helps? with|partial(?:ly)?|top[- ]?up|supplement\w*)\b')
# Neither the whole, nor how long a benefit lasts, is a limit on what it covers.
NO_LIMIT = re.compile(r'\b100 ?(?:%|per ?cent)|\b(?:up to|max(?:imum)?(?: of)?) (?:a )?[\w-]+ (?:\w+ )?(?:periods?|years?|months?|semesters?|terms?)\b')
COST = {'full tuition': re.compile(r'\b(?:tuition|fees?)\b'),
        'living costs': re.compile(r'\b(?:living|stipends?|allowances?|subsistence)\b'),
        'flights': re.compile(r'\b(?:air ?fares?|fares?|flights?|travel|tickets?|transport\w*)\b')}
REPAID = re.compile(r'\b(?:loans?|repay\w*|repaid)\b')


def contradiction(kind: str, value: str, excerpt: str) -> str | None:
    """What in the quote rules out a cover or relationship claim: ``denied``, ``limited`` or None.

    None does not mean the claim is right. It means code found nothing against it, and the
    evidence checker, which reads every language, has to judge the meaning. Wording that code
    does not recognise is never a reason to drop a claim. A denial or limit counts only in
    the clauses that name this cost; one clause that names it freely leaves it to the checker.
    """

    text, value = words(excerpt), words(value)
    if kind == 'funding_relationship':
        repaid = value in ('grant', 'tuition reduction') and REPAID.search(text) and not value_in_text(kind, value, excerpt)
        return 'denied' if repaid else None
    if kind != 'coverage' or value not in COST:
        return None
    text = re.sub(r'\b(?:no|not) (?:less|fewer) than\b', 'at least', text)
    clauses = [c for c in CLAUSE.split(text) if c.strip()]
    named = [c for c in clauses if COST[value].search(c)] or (clauses if len(clauses) == 1 else [])
    limit = TOPS_UP if value == 'living costs' else LIMITED
    found = ['denied' if DENIED.search(c) else 'limited' if limit.search(NO_LIMIT.sub('', c)) else None for c in named]
    if not found or None in found:
        return None
    return 'limited' if 'limited' in found else 'denied'


def value_in_text(kind: str, value: str, excerpt: str) -> bool:
    text = words(excerpt)
    value = words(value)
    if kind == 'amount':
        try:
            return amount_in_text(number(value), excerpt)
        except InvalidOperation:
            return False
    if kind == 'currency':
        aliases = {'cad': ('cad', 'ca$', 'c$', 'canadian dollars', 'dollars canadiens'),
                   'aud': ('aud', 'a$', 'au$', 'australian dollars', 'dollars australiens'),
                   'usd': ('usd', 'us$', 'us $', 'us dollars'), 'eur': ('eur', '€', 'euros'),
                   'gbp': ('gbp', '£', 'pounds sterling'), 'hkd': ('hkd', 'hk$', 'hk $'), 'nzd': ('nzd', 'nz$', 'nz $'),
                   # One sign for two currencies: the checker decides which one the page means.
                   'jpy': ('jpy', 'yen', '¥', '￥'), 'cny': ('cny', 'rmb', 'yuan', '¥', '￥')}
        return any(re.search(r'(?<!\w)' + re.escape(term) + r'(?![a-z])', text)
                   for term in aliases.get(value, (value,)))
    if kind == 'period':
        aliases = {'per year': ('per year', 'p.a.', 'annually', 'per annum', 'a year', 'each year', 'yearly', '/year', '/ year', 'annual', 'par année'),
                   'per month': ('per month', 'monthly', 'a month', 'each month', '/month', '/ month', 'par mois')}
        return any(term in text for term in aliases.get(value, (value,)))
    if kind == 'funding_relationship':
        aliases = {'grant': ('scholarship', 'stipend', 'award', 'grant', 'bourse', 'fellowship', 'bursary', 'allowance'),
                   'tuition reduction': ('tuition', 'fee offset', 'fees offset', 'exemption', 'fee waiver', 'course fee', 'program fee', 'fee reduction'),
                   'loan': ('loan',), 'employment': ('employment', 'salary')}
        return any(term in text for term in aliases.get(value, (value,)))
    if kind == 'coverage':
        text = re.sub(r'\b(?:no|not) (?:less|fewer) than\b', 'at least', text)  # a minimum, not a denial
        if re.search(r'\b(not|no|partial|partially|excluding|excludes)\b', text):
            return False
        patterns = {'full tuition': ('100% tuition', '100% of tuition', '100 per cent of tuition', '100 percent of tuition', 'full tuition', 'full cost of tuition', 'full course fee', 'all tuition'),
                    'living costs': ('stipend', 'living allowance', 'living costs', 'living expenses'),
                    'flights': ('airfare', 'flights', 'air ticket')}
        if value == 'full tuition' and re.search(r'\b100 ?(?:%|per ?cent) of (?:the |your )?(?:\w+ ){0,2}tuition\b', text):
            return True
        return value in patterns and any(term in text for term in patterns[value])
    if kind == 'rate_year':
        return re.search(r'(?<!\d)' + re.escape(value) + r'(?!\d)', text) is not None
    if kind in {'deadline', 'intake', 'application_route'}:
        return value in text
    return True  # prose semantics require the separate evidence checker
