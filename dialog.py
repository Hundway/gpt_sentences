import os
import sys
import random
from anki.notes import Note
from aqt import mw
from aqt.qt import (
    QDialog,
    QComboBox,
    QListWidgetItem,
    Qt,
)
from aqt.operations import QueryOp
from aqt.utils import tooltip

from . import form

sys.path.append(os.path.join(os.path.dirname(__file__), "lib"))

from openai import OpenAI
from fugashi import Tagger


class Dialog(QDialog):
    def __init__(self):
        QDialog.__init__(self, mw)
        self.form = form.Ui_Dialog()
        self.form.setupUi(self)
        self.show()

        # Addon variables
        self.sentence_items = []
        self.config = mw.addonManager.getConfig(__name__)

        # Load config variables to gui
        self.form.n_sentences.setValue(self.config["n_sentences"])
        self.form.min_sentence_length.setValue(self.config["min_sentence_length"])
        self.form.max_sentence_length.setValue(self.config["max_sentence_length"])
        self.form.proficiency.setText(self.config["proficiency"])
        self.form.use_known_vocab.setChecked(self.config["use_known_vocab"])
        self.form.highlight_target.setChecked(self.config["highlight_target"])

        # Set decks combo
        decks = [deck.name for deck in mw.col.decks.all_names_and_ids()]
        self.form.deck.addItems(decks)
        self.update_combo(self.form.deck, self.config["deck"])

        # Set note types combo
        note_types = [note_type.name for note_type in mw.col.models.all_names_and_ids()]
        self.form.note_type.addItems(note_types)
        self.update_combo(self.form.note_type, self.config["note_type"])

        # Set all combos with field items [sentence, translation, word]
        self.update_field_items()
        self.update_combo(self.form.sentence_field, self.config["sentence_field"])
        self.update_combo(self.form.translation_field, self.config["translation_field"])
        self.update_combo(self.form.word_field, self.config["word_field"])

        # Signals connection
        self.form.generate.clicked.connect(self.generate_sentences)
        self.form.create.clicked.connect(self.create_notes)
        self.form.note_type.currentIndexChanged.connect(self.update_field_items)

    def update_field_items(self) -> None:
        # Get the currently selected note type
        note_type = self.form.note_type.currentText()
        note_type = mw.col.models.by_name(note_type)

        # All field names for that note type
        field_names = mw.col.models.field_names(note_type)

        # Update the items of each field combo
        field_combos = [self.form.sentence_field, self.form.translation_field, self.form.word_field]
        for combo in field_combos:
            combo.clear()
            combo.addItems(field_names)

    @staticmethod
    def update_combo(combo: QComboBox, value: str) -> None:
        # Update a combo value only if it's in the items list
        if value not in [combo.itemText(i) for i in range(combo.count())]:
            value = combo.itemText(0)
        combo.setCurrentText(value)

    def generate_sentences(self):
        def generate(_):
            vocab = None
            if self.form.use_known_vocab.isChecked():
                note_type = self.form.note_type.currentText()
                note_field = self.form.sentence_field.currentText()
                vocab = self.extract_vocab(note_type, note_field)

            stream = self.gen_stream(
                self.form.word.text(),
                self.form.n_sentences.value(),
                self.form.min_sentence_length.value(),
                self.form.max_sentence_length.value(),
                self.form.proficiency.text(),
                vocab,
                self.form.highlight_target.isChecked(),
            )

            return self.parse_stream(stream)

        def add_to_gui(items):
            self.sentence_items = items
            self.form.sentences.clear()

            for sentence, translation in items:
                self.add_sentence_item(sentence, translation)

        QueryOp(
            parent=mw,
            op=generate,
            success=add_to_gui,
        ).without_collection().with_progress().run_in_background()

    @staticmethod
    def extract_vocab(note_type, sentence_field, max_words=1000) -> list[str]:
        tagger = Tagger()
        excluded_pos = ("助詞", "助動詞", "記号", "補助記号")

        vocab_set = set()
        note_ids = mw.col.find_notes(f'"note:{note_type}"')
        for i, nid in enumerate(note_ids):
            text = mw.col.get_note(nid)[sentence_field]
            vocab_set.update(
                [
                    word.feature.lemma
                    for word in tagger(text)
                    if word.feature.lemma and word.pos not in excluded_pos
                ]
            )
        vocab_list = [word.split("-")[0] for word in vocab_set]
        return random.sample(vocab_list, max_words)

    @staticmethod
    def gen_stream(
        target_word: str,
        n_sentences: int = 10,
        min_length: int = 10,
        max_length: int = 30,
        proficiency: str = "",
        known_vocab: list[str] | None = None,
        highlight_vocab: bool = True,
    ):
        client = OpenAI(
            api_key="sk-h5PwdxXJT5Mi4fGullJVO3yLxe32ScBQ2GNNGmgKa6YEIfp1",
            base_url="https://api.chatanywhere.org",
        )

        system_message = "You are a helpful assistant that generates language learning sentences."

        user_message = f"""
        You will generate {n_sentences} in Japanese for the word [{target_word}].
    
        Instructions:
        - The target word is: [{target_word}].
        - Sentence length should be between {min_length} and {max_length} characters.
        - Prefer longer sentences.
        - Sentence should be made in different contexts.
        - Output: 20 lines alternating Japanese sentence and its English translation (Japanese first, then English).
        - Only output the sentences and translations, no extra commentary.
        """

        if proficiency:
            user_message += f"\n- The user proficiency level is: {proficiency}."

        if known_vocab:
            user_message += (
                "\n- The user vocabulary include, but is not limited by, the following words:"
            )
            user_message += ", ".join(known_vocab)
            user_message += "\n- Generate sentences using known vocabulary, but new words as needed to make more natural and varied sentences."

        if highlight_vocab:
            user_message += "\n- Highlight the target word with <b></b> in each sentence."

        stream = client.chat.completions.create(
            model="gpt-4",
            messages=(
                {"role": "system", "content": system_message},
                {"role": "user", "content": user_message},
            ),
        )

        return stream

    @staticmethod
    def parse_stream(stream):
        text = stream.choices[0].message.content
        lines = list(filter(None, text.splitlines()))
        return [[lines[2 * i], lines[2 * i + 1]] for i in range(len(lines) // 2)]

    def add_sentence_item(self, sentence, translation):
        sentence = "<span style='font-family:Yu Mincho; font-size: 10pt;'>" + sentence + "</span>"
        translation = (
            "<span style='font-family:Yu Mincho; font-size: 8pt;'>" + translation + "</span>"
        )
        text = sentence + "<br>" + translation

        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.DisplayRole, text)
        self.form.sentences.addItem(item)

    def create_notes(self):
        selected_idxes = self.form.sentences.selectedIndexes()
        self.update_config()

        if not selected_idxes:
            return

        for idx in selected_idxes:
            model = mw.col.models.by_name(self.config["note_type"])
            deck_id = mw.col.decks.id("日本語::文章")

            note = Note(mw.col, model)
            note.note_type()["did"] = deck_id

            i = idx.row()
            note[self.config["sentence_field"]] = self.sentence_items[i][0]
            note[self.config["translation_field"]] = self.sentence_items[i][1]
            note[self.config["word_field"]] = self.form.word.text()

            mw.col.add_note(note, deck_id)
            # anki.hooks.note_will_be_added.append(lambda *args: print(args))

        self.form.sentences.clearSelection()
        tooltip("Created " + str(len(selected_idxes)) + " notes.")

    def update_config(self):
        self.config["n_sentences"] = int(self.form.n_sentences.text())
        self.config["min_sentence_length"] = int(self.form.min_sentence_length.text())
        self.config["max_sentence_length"] = int(self.form.max_sentence_length.text())
        self.config["proficiency"] = self.form.proficiency.text()
        self.config["use_known_vocab"] = self.form.use_known_vocab.isChecked()
        self.config["highlight_target"] = self.form.highlight_target.isChecked()
        self.config["deck"] = self.form.deck.currentText()
        self.config["note_type"] = self.form.note_type.currentText()
        self.config["sentence_field"] = self.form.sentence_field.currentText()
        self.config["translation_field"] = self.form.translation_field.currentText()
        self.config["word_field"] = self.form.word_field.currentText()
        mw.addonManager.writeConfig(__name__, self.config)
        return self.config
