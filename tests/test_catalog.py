from contextlib import contextmanager
import pytest
from app.catalog import VoiceCatalog
from app.errors import VoiceNotFound, VoiceUnavailable


class FakeBridge:
    def __init__(self, member=False):
        self.member = member

    def _jsb(self, method, params):
        if method == 'getUserSubcriptionInfo':
            return {'user_info': {'is_vip': self.member}}
        if method == 'getToneCategories':
            return {'tabs': [{'id': '1', 'key': 'all', 'name': '全部'}]}
        if params.get('categoryId'):
            if params['offset'] == 0:
                return {'resources': [
                    {'name': '音色甲', 'speakerId': 'speaker-a', 'effectId': 'effect-a', 'resourceId': 'resource-a', 'isClone': False, 'supported': True},
                    {'name': '音色甲', 'speakerId': 'speaker-a', 'effectId': 'effect-a', 'resourceId': 'resource-a', 'isClone': False, 'supported': True},
                    {'name': '普通音色', 'speakerId': 'speaker-c', 'effectId': 'effect-c', 'isClone': False},
                ], 'hasMore': True}
            return {'resources': [{'name': '会员音色', 'speakerId': 'speaker-b', 'effectId': 'effect-b', 'resourceId': 'resource-b', 'isVip': True}], 'hasMore': False}
        if params.get('keyword') == '会员音色':
            return {'resources': [{'name': '会员音色', 'speakerId': 'speaker-b', 'effectId': 'effect-b', 'resourceId': 'resource-b', 'isVip': True, 'isClone': False}], 'hasMore': False}
        return {'resources': [{'name': '普通音色', 'speakerId': 'speaker-c', 'effectId': 'effect-c', 'isClone': False}], 'hasMore': False}


def factory(member=False):
    @contextmanager
    def make():
        yield FakeBridge(member)
    return make


def test_sync_all_categories_deduplicates_and_paginates():
    voices = VoiceCatalog(factory()).list_voices()
    assert [v['name'] for v in voices] == ['音色甲', '普通音色', '会员音色']
    assert voices[0]['category_name'] == '全部'


def test_resolves_by_name_or_speaker_id():
    catalog = VoiceCatalog(factory())
    with factory()() as bridge:
        assert catalog.resolve('普通音色', bridge)['speakerId'] == 'speaker-c'
        assert catalog.resolve('speaker-c', bridge)['name'] == '普通音色'


def test_vip_voice_not_rejected_locally():
    """isVip 只作标识：权限由剪映任务接口判定，不在本地提前拒绝。"""
    with factory()() as bridge:
        selected = VoiceCatalog(factory()).resolve('会员音色', bridge)
    assert selected['speakerId'] == 'speaker-b'
    assert selected['isVip'] is True


def test_unsupported_voice_excluded_from_catalog():
    """supported=False 的音色在同步阶段即被排除，调用时得到 404 而非本地 403。"""
    class UnsupportedBridge(FakeBridge):
        def _jsb(self, method, params):
            if method == 'getToneCategories':
                return {'tabs': [{'id': '1', 'key': 'all', 'name': '全部'}]}
            if params.get('categoryId'):
                return {'resources': [{
                    'name': '停用音色', 'speakerId': 'speaker-x', 'effectId': 'effect-x',
                    'supported': False, 'isClone': False,
                }], 'hasMore': False}
            return {'resources': [], 'hasMore': False}

    @contextmanager
    def make():
        yield UnsupportedBridge()

    catalog = VoiceCatalog(make)
    assert catalog.list_voices() == []
    with make() as bridge:
        with pytest.raises(VoiceNotFound):
            catalog.resolve('停用音色', bridge)


def test_allows_vip_voice_for_member():
    with factory(True)() as bridge:
        assert VoiceCatalog(factory(True)).resolve('会员音色', bridge)['isVip']


def test_rejects_unknown_voice():
    with factory()() as bridge:
        with pytest.raises(VoiceNotFound):
            VoiceCatalog(factory()).resolve('不存在', bridge)
