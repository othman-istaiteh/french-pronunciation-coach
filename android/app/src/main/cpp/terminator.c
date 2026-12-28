// Newer versions of espeak-ng have this function, and stand_ins/espeakbridge.py needs it: like espeak_TextToPhonemes,
// but it also tells how the clause ended (full stop, comma and so on).

#include <espeak-ng/espeak_ng.h>
#include <espeak-ng/speak_lib.h>

#include <espeak-ng/encoding.h>

#include "dictionary.h"
#include "readclause.h"
#include "phoneme.h"
#include "synthesize.h"
#include "translate.h"

__attribute__((visibility("default")))
const char *espeak_TextToPhonemesWithTerminator(const void **text, int text_mode, int phoneme_mode, int *terminator) {
	if (p_decoder == NULL)
		p_decoder = create_text_decoder();
	if (text_decoder_decode_string_multibyte(p_decoder, *text, translator->encoding, text_mode) != ENS_OK)
		return NULL;
	TranslateClauseWithTerminator(translator, NULL, NULL, terminator);
	*text = text_decoder_get_buffer(p_decoder);
	return GetTranslatedPhonemeString(phoneme_mode);
}
