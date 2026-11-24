import pytest

from ingest.crawl_queue import MAX_ATTEMPTS, CrawlQueue


@pytest.fixture
def queue(tmp_path):
    q = CrawlQueue(tmp_path / "crawl.db")
    yield q
    q.close()


def test_add_many_ignores_duplicates_and_lowercases(queue):
    assert queue.add_many(["Alice", "bob"], "popular") == 2
    assert queue.add_many(["alice", "carol"], "popular") == 1
    assert queue.stats()["known"] == 3


def test_next_batch_is_oldest_first(queue):
    queue.add_many(["a", "b"], "popular")
    queue.add_many(["c"], "followers:a")
    assert queue.next_batch(10) == ["a", "b", "c"]


def test_done_users_leave_the_batch(queue):
    queue.add_many(["a", "b"], "popular")
    queue.mark("a", "done", favorites_count=4)
    queue.mark("b", "missing")
    assert queue.next_batch(10) == []
    assert queue.loaded_count() == 1


def test_failed_users_retried_until_max_attempts(queue):
    queue.add_many(["a"], "popular")
    for _ in range(MAX_ATTEMPTS - 1):
        queue.mark("a", "failed")
        assert queue.next_batch(10) == ["a"]
    queue.mark("a", "failed")
    assert queue.next_batch(10) == []


def test_only_users_with_favorites_get_expanded(queue):
    queue.add_many(["nofavs", "hasfavs"], "popular")
    queue.mark("nofavs", "done", favorites_count=0)
    queue.mark("hasfavs", "done", favorites_count=4)
    assert queue.next_to_expand() == "hasfavs"
    queue.mark_expanded("hasfavs")
    assert queue.next_to_expand() is None


def test_stats_split_loaded_and_no_favorites(queue):
    queue.add_many(["a", "b", "c"], "popular")
    queue.mark("a", "done", favorites_count=4)
    queue.mark("b", "done", favorites_count=0)
    s = queue.stats()
    assert (s["loaded (has favorites)"], s["no favorites"], s["pending"]) == (1, 1, 1)
