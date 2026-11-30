"""The sign-in pop-up's image (docs/rigo-parity 02 EV-19; Rigo's Popup Display): one for wide screens and one for
phones, PNG or JPG, shown once per person until its date; never for a draft."""
import base64

import pytest

from empora.core.errors import BadRequestError, ForbiddenError
from empora.engage import services as S
from empora.files import service as files
from empora.relations import services as R
from tests.support.images import png_bytes

from .conftest import client_for

PNG = 'data:image/png;base64,' + base64.b64encode(png_bytes()).decode()
PDF = 'data:application/pdf;base64,' + base64.b64encode(b'%PDF-1.4\n%%EOF').decode()


def image(user, name='banner.png'):
    return files.upload(user, {'purpose': 'notice_image', 'filename': name, 'dataUrl': PNG})['id']


def test_only_png_or_jpg_is_a_pop_up_image(world):
    with pytest.raises(BadRequestError):
        files.upload(world.hr, {'purpose': 'notice_image', 'filename': 'circular.pdf', 'dataUrl': PDF})


def test_a_published_pop_up_shows_its_image_once_and_a_draft_never(world):
    w = world
    web, phone = image(w.hr, 'wide.png'), image(w.hr, 'phone.png')
    d = S.post_announcement(w.hr, {'title': 'Tihar greetings', 'body': 'Happy Tihar', 'status': 'draft', 'popup': True,
                                   'popupImageWebId': web, 'popupImageMobileId': phone})
    # A draft is never shown, image or not.
    assert R.popups(w.sita)['popups'] == []
    assert client_for(w.sita).get(f"/api/v1/engage/announcements/{d['id']}/popup-image/web").status_code == 404
    S.publish_announcement(w.hr, d['id'])
    [p] = R.popups(w.sita)['popups']
    assert (p['id'], p['imageWeb'], p['imageMobile']) == (d['id'], True, True)
    c = client_for(w.sita)
    wide = c.get(f"/api/v1/engage/announcements/{d['id']}/popup-image/web")
    narrow = c.get(f"/api/v1/engage/announcements/{d['id']}/popup-image/mobile")
    assert wide.status_code == narrow.status_code == 200 and wide['Content-Type'] == 'image/png'
    assert client_for(w.foreign_hr).get(f"/api/v1/engage/announcements/{d['id']}/popup-image/web").status_code == 404
    # Once per person.
    R.dismiss_popup(w.sita, d['id'])
    assert R.popups(w.sita)['popups'] == []
    # The notices list carries the images, and a copy keeps them.
    row = next(a for a in S.list_announcements(w.hr, {'all': '1'}) if a['id'] == d['id'])
    assert (row['popupImageWebId'], row['popupImageMobileId']) == (web, phone)
    cp = S.copy_announcement(w.hr, d['id'])
    row = next(a for a in S.list_announcements(w.hr, {'all': '1'}) if a['id'] == cp['id'])
    assert (row['popupImageWebId'], row['popupImageMobileId']) == (web, phone)


def test_one_image_serves_both_sizes_and_hr_changes_it_on_a_draft(world):
    w = world
    d = S.post_announcement(w.hr, {'title': 'Safety week', 'body': 'Wear your helmet', 'status': 'draft', 'popup': True})
    web = image(w.hr)
    S.edit_announcement(w.hr, d['id'], {'popupImageWebId': web})
    S.publish_announcement(w.hr, d['id'])
    [p] = R.popups(w.sita)['popups']
    assert (p['imageWeb'], p['imageMobile']) == (True, False)
    assert client_for(w.sita).get(f"/api/v1/engage/announcements/{d['id']}/popup-image/mobile").status_code == 200
    with pytest.raises(ForbiddenError):
        S.edit_announcement(w.ram, d['id'], {'popupImageWebId': None})
    # A notice without a pop-up keeps no image.
    n = S.post_announcement(w.hr, {'title': 'Plain', 'body': 'x', 'popupImageWebId': image(w.hr)})
    row = next(a for a in S.list_announcements(w.hr, {'all': '1'}) if a['id'] == n['id'])
    assert row['popupImageWebId'] is None
