"""Project the MMG inspection equipment list from the current published inventory."""
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
import re

from mmg_asset_barcodes import is_mmg, physical_reference
from stocktake_store import published_report, report_version
from upload_policy import MMG_SCHEDULE


RADIO_ACCESSORY = re.compile(r'\b(?:HOLSTER|BELT CLIP|CARRY (?:CASE|BAG)|BATTERY (?:COVER|DOOR)|'
                             r'POUCH|ANTENNA|AERIAL|MICROPHONE)\b')
RADIO_WITH_POWER = re.compile(r'\b(?:CHARGER|CHARGING|BATTERY (?:POWERED|OPERATED)|WITH (?:A )?BATTER(?:Y|IES))\b')
PACK_TYPES = {'BATTERY', 'BATTERIES', 'BATTERY PACK', 'BATTERY PACKS', 'POWER TOOL BATTERIES',
              'RADIO BATTERY', 'RADIO BATTERIES', 'DISPOSABLE BATTERIES', 'REPLACEABLE CELLS'}


class CatalogueError(ValueError):
    """The MMG inventory is unavailable or belongs to a different job."""


def _words(value):
    return ' '.join(re.findall(r'[A-Z0-9]+', str(value or '').upper()))


def _classification(group, subtype, scope, priority='primary'):
    return {'category': group, 'subtype': subtype, 'scope': scope, 'priority': priority}


def _mains_supply(name, variant):
    return bool(re.search(r'\b(?:MAINS|CORDED|(?:220|230|240|400|415) ?V(?:AC)?)\b', name)
                or re.search(r'(?:220|230|240|400|415)V', variant))


def _tool_battery(name, product):
    """A removable power pack has different identity requirements from the tool it powers."""
    if not re.search(r'\bBATTER(?:Y|IES)\b', name):
        return False
    if re.search(r'\b(?:POWERED|OPERATED|CHARGER|CHARGING|HOLDER|CASE|ADAPT(?:ER|OR)|COVER)\b', name):
        return False
    if re.search(r'\bBATTER(?:Y|IES) (?:PACK )?FOR\b', name):
        return True
    if re.search(r'\b(?:DRILL|GRINDER|WRENCH|SAW|LIGHT|FAN|IMPACT|RIVETER|BLOWER|DRIVER|TORCH)\b', name):
        return False
    return (name in {'BATTERY', 'BATTERIES'} or 'BATTERY PACK' in name or 'BATTERIES' in product
            or re.search(r'\b(?:\d+(?: \d+)? ?(?:AH|V)|POWER TOOL|CORDLESS|LI ION|LITHIUM ION|M12|M18|M28|AAA?)\b', name))


def _equipment_group(description, family='', product='', variant=''):
    """Identify register candidates by equipment type. Classification is independent of test results."""
    name = _words(description)
    family, product, variant = map(_words, (family, product, variant))
    if not name:
        return None
    # Several self-retracting lifelines are catalogued under Slings, Shackles & Clamps.
    if 'TOOL LANYARD' in name or 'TOOL TETHER' in name or product == 'TOOL LANYARD':
        return _classification('height', 'Tool tether / dropped-object prevention', 'Tool retention', 'related')
    if 'HARNESS' in name and not re.search(r'WIRING HARNESS|CABLE HARNESS', name):
        return _classification('height', 'Fall-arrest harness', 'Personal fall protection')
    if re.search(r'INERTIA REEL|FALL ARREST|SELF RETRACT|RETRACT(?:ABLE|ING) LANYARD|LANYARD RETRACTABLE', name):
        return _classification('height', 'Retractable fall arrester', 'Personal fall protection')
    if 'LANYARD' in name:
        return _classification('height', 'Personal rope lanyard', 'Personal fall protection')
    if re.search(r'GOTCHA|HEIGHT RESCUE|RESCUE KIT|RESCUE TRIPOD|DAVIT RESCUE', name):
        return _classification('height', 'Height rescue kit', 'Rescue equipment')
    if re.search(r'SAFETY STEP|\b(?:PLATFORM|EXTENSION|STEP) LADDER\b|^LADDER\b', name):
        return _classification('height', 'Access equipment', 'Access equipment', 'related')
    if re.search(r'ROOF ANCHOR|FALL PROTECTION ANCHOR|ANCHOR STRAP|HORIZONTAL LIFELINE', name):
        return _classification('height', 'Anchor or lifeline', 'Fall-protection anchorage')
    if ('SLING' in name.split() or 'SLINGS' in name.split()) and not re.search(r'SLING BAG|ARM SLING', name):
        subtype = 'Endless round sling' if 'ENDLESS' in name and ('RND' in name or 'ROUND' in name) else 'Lifting sling'
        return _classification('lifting', subtype, 'Load lifting')
    if re.search(r'\b(?:SHACKLE|HOIST|TIRFOR|SNATCH BLOCK|CHAIN (?:BLOCK|PULLER)|LEVER BLOCK|'
                 r'LIFTING (?:BEAM|CLAMP|EYE|CHAIN|HOOK|JACK)|BEAM (?:CLAMP|TROLLEY)|PLATE CLAMP|SPREADER BEAM)\b', name):
        return _classification('lifting', 'Lifting and rigging equipment', 'Load lifting')

    def electrical(subtype, scope):
        return _classification('electrical', subtype, scope, 'primary' if scope == 'Mains' else 'related')

    mains = _mains_supply(name, variant)
    low_voltage = bool(re.search(r'\b(?:5|9|12|18|24|36|48) ?V(?:DC)?\b', name))
    if 'EXTENSION LEAD' in name and (mains or not low_voltage):
        return electrical('Extension leads', 'Mains')
    if 'DISTRIBUTION BOARD' in name:
        return electrical('Portable distribution boards', 'Mains')
    if re.search(r'EARTH LEAKAGE|\bRCD\b', name):
        return electrical('Earth-leakage protection devices', 'Mains')
    if name.startswith('WELDER') and mains:
        return electrical('Electric welding machines', 'Mains')
    if name.startswith(('WELDING EARTH', 'WELDING HAND PIECE', 'WELDING LEAD')):
        return electrical('Welding cables, clamps and holders', 'Welding output circuit')
    if name.startswith(('CABLE HOOK', 'LEAD STAND')):
        return electrical('Lead support accessories', 'Unpowered accessory')
    if name.startswith('SCREWDRIVER') and 'INSULATED' in name:
        return electrical('Insulated hand tools', 'Unpowered hand tool')
    if re.search(r'\b(?:CHARGERS?|CHARGING (?:CRADLE|DOCK|BASE|STATION))\b', name):
        return electrical('Battery chargers', 'Mains' if mains else 'Confirm supply on unit')
    if re.search(r'\bRADIOS?\b', name) and RADIO_ACCESSORY.search(name):
        return _classification('radio', 'Radio accessories', 'Equipment tracking')
    if (re.search(r'\bRADIOS?\b', name) and re.search(r'\bBATTER(?:Y|IES)\b', name)
            and not RADIO_WITH_POWER.search(name)):
        return electrical('Radio batteries', 'Battery pack')
    if name.startswith(('MOTOROLA RADIO', 'TWO WAY RADIO', 'HANDHELD RADIO')) or ('RADIO' in name and RADIO_WITH_POWER.search(name)):
        return electrical('Two-way radios', 'Battery-powered electronics')
    if _tool_battery(name, product):
        if re.search(r'\bAAA?\b', name):
            return electrical('Replaceable cells', 'Battery pack')
        return electrical('Power-tool batteries', 'Battery pack')
    if name.startswith('VERNIER DIGITAL') or 'ELECTRONIC LEVEL' in name or (name.startswith('LEVEL ') and 'ELECTRONIC' in name):
        return electrical('Electronic measuring instruments', 'Battery-powered electronics')
    if name.startswith(('HEADLAMP', 'HEAD LAMP')):
        return electrical('Headlamps', 'Portable lighting')
    if name.startswith('VACUUM WET DRY'):
        return electrical('Wet and dry vacuums', 'Mains' if mains else 'Confirm supply on unit')
    dual_power = 'DUEL POWER' in name or 'DUAL POWER' in name
    if 'LIGHT' in name.split() and ('LED' in name or 'TOWER LIGHT' in name or 'LIGHT' in product or 'LIGHTING' in family):
        if dual_power:
            return electrical('Dual-power lighting', 'Mains' if mains else 'Check both supply connections')
        if 'BATTERY' in name or 'CORDLESS' in name or 'CORDLESS' in product:
            return electrical('Cordless lighting', 'Battery powered')
        return electrical('Portable lighting', 'Mains' if mains else 'Confirm supply on unit')
    if dual_power and mains:
        return electrical('Dual-power equipment', 'Mains')
    if ('CORDLESS' in name or 'BATTERY' in name or 'CORDLESS EQUIPMENT' in family) and not name.startswith('AIR '):
        if 'FAN' in name:
            return electrical('Jobsite fans', 'Cordless family; check unit for alternate input')
        return electrical('Cordless power tools', 'Battery powered')
    if mains:
        return electrical('Ventilation fans' if 'FAN' in name else 'Corded power tools', 'Mains')
    if 'ELECTRIC' in name.split() or 'EXTENSION LEAD' in name:
        return electrical('Electrical equipment', 'Confirm supply on unit')
    return None


def register_owner(owner, description=''):
    """Display the recorded owner, or an explicit ownership mark when the owner field is empty."""
    owner = str(owner or '').strip()
    if is_mmg(owner) or _words(owner) in {'MMMG', 'MMG OWNED', 'MMG AUSTRALIA LTD'}:
        return 'MMG'
    if not owner and re.search(r'\b(?:MMG OWNED|OWNED BY MMG)\b', _words(description)):
        return 'MMG'
    return 'Coates' if owner.casefold() == 'coates' else owner


def _tracking_registers(category, name, family, product, variant, subtype):
    if category == 'radio_battery':
        return ['radio_battery', 'battery']
    keys = [category] if category in ('height', 'lifting', 'radio', 'battery') else []
    # Seven Milwaukee power-tool packs are filed as 'Radio Battery' in SiteIQ.
    # The actual item description takes precedence over that product grouping.
    radio = (category == 'radio' or _words(subtype) in {'RADIO BATTERY', 'RADIO BATTERIES', 'TWO WAY RADIOS'}
             or bool(re.search(r'\b(?:RADIOS?|WALKIE TALKIE)\b', name)))
    if not radio and product in {'RADIO', 'HANDHELD RADIO', 'TWO WAY RADIO', 'RADIO BATTERY'}:
        radio = not re.search(r'\b(?:MILWAUKEE|MAKITA|DEWALT|BOSCH|POWER TOOL)\b', name)
    removable_accessory = RADIO_ACCESSORY.search(name)
    if radio:
        pack = (_words(subtype) in {'RADIO BATTERY', 'RADIO BATTERIES'} or product == 'RADIO BATTERY'
                or re.search(r'\bBATTER(?:Y|IES)\b', name))
        separate_pack = pack and not removable_accessory and not RADIO_WITH_POWER.search(name)
        register = 'radio_battery' if separate_pack else 'radio'
        if separate_pack and 'radio' in keys:
            keys.remove('radio')
        if register not in keys:
            keys.append(register)
    battery = ('radio_battery' in keys or _words(subtype) in PACK_TYPES
               or subtype in {'Two-way radios', 'Battery chargers', 'Cordless power tools', 'Cordless lighting',
                              'Electronic measuring instruments', 'Headlamps', 'Jobsite fans'}
               or re.search(r'\b(?:BATTER(?:Y|IES)|CORDLESS|RECHARGEABLE|M12|M18)\b', name)
               or 'CORDLESS' in family.split() or 'CORDLESS' in product.split()
               or re.search(r'(?:CORDLESS|\d+MMBAT$)', variant)
               or (radio and re.search(r'\b(?:HANDHELD|HAND HELD|PORTABLE|WALKIE TALKIE)\b', name)))
    if battery and not removable_accessory and 'battery' not in keys:
        keys.append('battery')
    return keys


def register_fields(asset):
    """Reclassify current, workbook and saved register records using the same rules."""
    return _register_fields(asset, _equipment_group(asset.get('description'), asset.get('family'), asset.get('product'),
                                                   asset.get('product_code')))


def _register_fields(asset, equipment):
    category = asset.get('category', '')
    name, family, product, variant = map(_words, (asset.get(k) for k in ('description', 'family', 'product', 'product_code')))
    recorded_type = asset.get('subtype') or ''
    if category == 'other' and not equipment:
        equipment = _equipment_group(recorded_type)
        if not equipment:
            category = next((key for key in (asset.get('registers') or ())
                             if key in ('height', 'lifting', 'radio_battery', 'radio', 'battery')), category)
    subtype = equipment['subtype'] if equipment else recorded_type
    if not equipment and asset.get('scope') == 'Battery pack' and _words(subtype) not in PACK_TYPES:
        subtype = 'Battery pack'
    if category in ('', 'other') and equipment:
        category = equipment['category']
    tracking = _tracking_registers(category, name, family, product, variant, subtype)
    equipment_scope = equipment['scope'] if equipment else ''
    supply_recorded = asset.get('scope') == 'Mains' and equipment_scope in (
        '', 'Check both supply connections', 'Confirm supply on unit', 'Cordless family; check unit for alternate input')
    mains = equipment_scope == 'Mains' or supply_recorded
    registers = (['electrical'] if mains else []) + tracking
    pack = 'radio_battery' in registers or _words(subtype) in PACK_TYPES
    return {'category': registers[0] if registers else '', 'registers': registers, 'serial_applicable': not pack}


def register_memberships(category, description, family='', product='', variant='', *, subtype=''):
    return register_fields(dict(category=category, description=description, family=family, product=product,
                                product_code=variant, subtype=subtype))['registers']


def classify(description, family='', product='', variant=''):
    group = _equipment_group(description, family, product, variant)
    fields = _register_fields(dict(group or {}, description=description, family=family, product=product,
                                   product_code=variant), group)
    if not fields['registers']:
        return None
    if group is None:
        primary = fields['category']
        title = {'radio': 'Radio equipment', 'radio_battery': 'Radio batteries', 'battery': 'Battery equipment'}[primary]
        group = _classification(primary, title, 'Equipment tracking')
    if fields['category'] in {'battery', 'radio', 'radio_battery'}:
        group['priority'] = 'primary'
    return {**group, **fields}


def _supply(name):
    name = _words(name)
    if name.startswith('BATTERY NONRCHG'):
        return dict(_classification('battery', 'Disposable batteries', 'Electrical supplies', 'related'),
                    registers=['battery'], serial_applicable=False)
    group = classify(name)
    if group and (not group['serial_applicable'] or group['category'] in ('height', 'lifting')):
        return dict(group, serial_applicable=False)
    return None


def stock_memberships(row):
    """Recover the register of a quantity-only record from a current or older stock sheet."""
    if row.get('category') in ('height', 'lifting', 'battery', 'radio_battery'):
        return register_fields(row)['registers']
    group = _supply(row.get('description'))
    return group['registers'] if group else []


def project(report):
    register = report.get('stocktake') or {}
    if register.get('schedule') != MMG_SCHEDULE or not isinstance(register.get('rows'), list):
        raise CatalogueError('The published MMG stock inventory is unavailable.')
    variants = {asset['id']: variant.get('variant', '') for variant in (report.get('utilisation') or {}).get('variants', ())
                for asset in variant.get('assets', ()) if asset.get('id')}
    usage = {line['sku']: line for line in (report.get('consumable_usage') or {}).get('rows', ()) if line.get('sku')}
    claims = defaultdict(set)
    for row in register['rows']:
        for field in ('key', 'barcode'):
            if row.get(field):
                claims[row[field].casefold()].add((row.get('kind'), row.get('key')))

    markings = report.get('mmg_asset_barcodes') or {}
    assets, stock_lines = [], []
    for row in register['rows']:
        kind, key = row.get('kind'), str(row.get('key') or '').strip()
        if not key or kind not in ('tool', 'cons'):
            continue
        name = row.get('name', '')
        owner = register_owner(row.get('owner'), name)
        group = classify(name, row.get('family'), row.get('product'), variants.get(key)) if kind == 'tool' else _supply(name)
        if group is None:
            continue
        item = dict(group, description=name, owner=owner, location=row.get('storage_unit') or row.get('tool_store') or '',
                    source_ref=key)
        if kind == 'tool':
            scan = row.get('barcode') or ''
            if scan.casefold() == key.casefold() or claims[scan.casefold()] != {('tool', key)}:
                scan = ''
            physical = key
            if is_mmg(owner):
                physical = physical_reference(key, markings.get(key)) or ''
            elif owner and owner.casefold() != 'coates' and scan and not scan.upper().startswith(('COA~', 'COA-', 'ZINI')):
                physical = scan
            if scan.casefold() == physical.casefold():
                scan = ''
            assets.append(dict(item, id='rental:' + key.casefold(), physical_ref=physical or '', barcode=scan, source='Rental Stock',
                               product_code=variants.get(key, ''), stock_status=row.get('status') or ''))
        else:
            quantities = usage.get(key, {})
            stock_lines.append(dict(item, available=quantities.get('available_for_mmg', row.get('expected')),
                                    issued=quantities.get('issued'), returned=quantities.get('credited'),
                                    barcode=row.get('barcode') or '', source='Sales Stock'))
    order = lambda row: (row['description'].casefold(), row['source_ref'].casefold())
    return {'as_at': (report.get('utilisation') or {}).get('asat') or report.get('asat') or '',
            'sales_as_at': report.get('sales_asat') or '',
            'assets': sorted(assets, key=order), 'stock_lines': sorted(stock_lines, key=order)}


@lru_cache(maxsize=1)
def _published_catalogue(path, revision):
    return project(published_report(path))


def catalogue(data_dir):
    path = Path(data_dir) / 'report.html'
    try:
        while True:
            revision = report_version(path.stat())
            result = _published_catalogue(path, revision)
            if revision == report_version(path.stat()):
                return result
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
        raise CatalogueError('The published MMG stock inventory is unavailable.') from exc
