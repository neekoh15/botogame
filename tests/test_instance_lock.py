from pathlib import Path

from ogame_bot.instance_lock import InstanceLock, lock_file_for


def test_second_acquisition_fails_until_the_first_releases(tmp_path: Path):
    path = tmp_path / "profile.lock"
    first, second = InstanceLock(path), InstanceLock(path)
    assert first.acquire()
    assert not second.acquire()
    first.release()
    assert second.acquire()
    second.release()


def test_lock_file_sits_beside_the_profile_folder(tmp_path: Path):
    profile = tmp_path / "chrome-profile"
    assert lock_file_for(profile).parent == tmp_path
    assert lock_file_for(profile) != profile
