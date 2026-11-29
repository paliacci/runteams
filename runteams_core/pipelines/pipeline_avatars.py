"""Pipeline presets and portable icon attachments."""
import hashlib
from functools import lru_cache

from runteams_core.authoring.creator_contracts import CreatorContractError
from runteams_core.employees import employee_avatars
from runteams_core.foundation.resources import root as resource_root


PREFIX = 'preset:pipeline:'
PRESETS = (
    ('flow', 'Conveyor'), ('branch', 'Bonsai'), ('merge', 'Folded paper'), ('loop', 'Tape spool'),
    ('steps', 'Staircase'), ('queue', 'File rack'), ('relay', 'Two-way radios'), ('hub', 'Dock'),
    ('layers', 'Material samples'), ('grid', 'Ceramic tray'), ('orbit', 'Saturn model'), ('lanes', 'Model tracks'),
    ('compass', 'Pocket compass'), ('assembly', 'Gearbox'),
)
PRESET_IDS = frozenset(key for key, _ in PRESETS)


def preset_src(reference):
    key = reference.removeprefix(PREFIX)
    return f'/worker-avatars/pipeline/{key}.webp' if reference.startswith(PREFIX) and key in PRESET_IDS else ''


@lru_cache(maxsize=len(PRESETS))
def _preset_picture(reference):
    src = preset_src(reference)
    if not src:
        raise CreatorContractError('invalid_pipeline_avatar', '预设图标不存在。')
    picture = (resource_root() / 'web' / src.lstrip('/')).read_bytes()
    path = f'assets/avatars/{hashlib.sha256(picture).hexdigest()}.webp'
    employee_avatars.validate_image(path, picture)
    return path, picture


def prepare_picture(value):
    if isinstance(value, str) and value.startswith(PREFIX):
        return _preset_picture(value)
    return employee_avatars.prepare_picture(value)


def preset_items():
    return [
        {'id': key, 'label': label, 'avatar': PREFIX + key, 'src': preset_src(PREFIX + key),
         'asset_avatar': _preset_picture(PREFIX + key)[0]}
        for key, label in PRESETS
    ]


def source_attachment(reference, files):
    if reference.startswith(PREFIX):
        if not preset_src(reference):
            raise CreatorContractError('invalid_pipeline_avatar', '预设图标不存在。')
        return None
    picture = employee_avatars.attachment(reference, files)
    if picture is None and not employee_avatars.preset_src(reference):
        raise CreatorContractError('invalid_pipeline_avatar', '请选择预设图标或使用随源码保存的图片。')
    return picture


def source_fields(asset, files):
    if 'avatar' not in asset:
        return {}
    reference = asset['avatar']
    picture = source_attachment(reference, files)
    return {'avatar': reference, **({'avatar_file': picture} if picture else {})}


def image_src(asset):
    reference = asset.get('avatar')
    if employee_avatars.bundled(reference):
        return employee_avatars.verify_attachment(reference, asset.get('avatar_file'))
    if 'avatar_file' in asset:
        raise CreatorContractError('invalid_pipeline_avatar', '智能体团队图标附件与引用不匹配。')
    if reference is None:
        return ''
    url = preset_src(reference) or employee_avatars.preset_src(reference)
    if not url:
        raise CreatorContractError('invalid_pipeline_avatar', '预设图标不存在。')
    return url
