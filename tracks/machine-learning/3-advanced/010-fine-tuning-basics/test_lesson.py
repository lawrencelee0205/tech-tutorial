import pytest
import torch
from torch import nn

torch.set_num_threads(1)  # tiny tensors: thread overhead costs more than it saves


@pytest.fixture
def m(load):
    return load("finetune")


def test_freeze_and_count(m):
    model = nn.Sequential(nn.Linear(10, 5), nn.ReLU(), nn.Linear(5, 2))
    assert m.count_trainable(model) == (10 * 5 + 5) + (5 * 2 + 2)
    m.freeze(model[0])
    assert m.count_trainable(model) == 5 * 2 + 2
    assert not model[0].weight.requires_grad


def test_transfer_beats_training_from_scratch(m):
    (X_a, y_a), (X_tr, y_tr), (X_te, y_te) = m.make_tasks(seed=0)
    assert len(X_tr) == 40  # tiny labelled set

    torch.manual_seed(0)
    backbone = m.pretrain(m.build_backbone(), X_a, y_a, n_classes=10)
    before = [p.clone() for p in backbone.parameters()]
    model = m.fine_tune_head(backbone, X_tr, y_tr, n_classes=3)
    assert m.count_trainable(model) == 32 * 3 + 3  # only the head
    for old, new in zip(before, backbone.parameters()):
        assert torch.equal(old, new), "the frozen backbone must not change"
    transfer_acc = m.accuracy(model, X_te, y_te)

    torch.manual_seed(0)
    scratch = nn.Sequential(m.build_backbone(), nn.Linear(32, 3))
    m.train_classifier(scratch, scratch.parameters(), X_tr, y_tr, epochs=200, batch_size=len(X_tr))
    scratch_acc = m.accuracy(scratch, X_te, y_te)

    assert transfer_acc > 0.7
    assert transfer_acc > scratch_acc + 0.1


def test_lora_starts_as_identity_and_trains_few_weights(m):
    torch.manual_seed(0)
    base = nn.Linear(50, 64)
    original = base.weight.clone()
    lora = m.LoRALinear(base, r=4, alpha=8.0)
    x = torch.randn(16, 50)
    assert torch.allclose(lora(x), base(x))  # B = 0: no change until training
    assert m.count_trainable(lora) == 4 * (50 + 64)  # 456 instead of 50 * 64 + 64 = 3264

    target = torch.randn(16, 64)
    opt = torch.optim.Adam([p for p in lora.parameters() if p.requires_grad], lr=0.01)
    for _ in range(50):
        opt.zero_grad()
        nn.functional.mse_loss(lora(x), target).backward()
        opt.step()
    assert torch.equal(base.weight, original)  # the pretrained weight is untouched
    assert lora.B.abs().sum() > 0  # the adapter learned something
    with torch.no_grad():
        merged = x @ lora.merged_weight().T + base.bias
        assert torch.allclose(merged, lora(x), atol=1e-5)  # mergeable into one plain matrix
