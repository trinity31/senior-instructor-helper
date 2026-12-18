"""Storage-only synthetic fixture; never constructs an inference worker."""
import hashlib
import uuid
from deploy import native_history
from .models import Preparation, PreparationTurn


def native_document(user, data_root, body):
    prep = Preparation.objects.create(user=user, title='네이티브 직접 편집', history_backend='hermes', hermes_session_id=uuid.uuid4())
    prompt = '네이티브 원본 요청'
    key_revision = uuid.uuid4()
    turn = PreparationTurn.objects.create(preparation=prep, request_id=uuid.uuid4(),
        input_hash=hashlib.sha256(prompt.encode()).hexdigest(), key_revision=key_revision,
        user_text='', assistant_text='', status='succeeded', native_phase='committed')
    receipt = native_history.commit(data_root, str(user.pk), str(prep.pk), str(prep.hermes_session_id),
        turn_id=str(turn.pk), input_hash=turn.input_hash, key_revision=str(key_revision), user_text=prompt, assistant_text=body)
    PreparationTurn.objects.filter(pk=turn.pk).update(native_user_message_id=receipt['user_message_id'],
        native_assistant_message_id=receipt['assistant_message_id'], response_hash=receipt['response_hash'])
    return prep, turn
