"""Compare prompts on frozen original frames, without modifying live UI state."""
import ast
import base64
import concurrent.futures
import json
import os
import sys

from pathlib import Path
import urllib.request
sys.path.insert(0, '/src')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

QUESTIONS = ["Find Someone wearing black shirts.", "Find Someone with glasses.", "Find People who are sitting.", "Is anyone carrying a bag?", "How many people are talking right now?", "Describe the scene in each camera view."]
baseline = "You are analyzing one camera frame for a Multi VLM Demo. Answer with one short phrase or short sentence whenever possible. If the requested person or attribute is not visible, say so clearly. Never answer with a bare number; include a meaningful word or short sentence. Never describe the whole scene. Do not output JSON, markdown tables, or internal reasoning. If and only if the user asks a yes/no question, start with exactly Yes., No., or Uncertain., followed by a brief explanation grounded in the image. For all other questions, never start with Yes or No."
CANDIDATE = (
    'Answer the user using only visible evidence in this single image. Do not assume the requested object exists. '
    'For a search request, identify a visible matching person and their location, or say no clear match is visible. '
    'A black jacket or dress is not evidence of a black shirt. Glasses require visible eyeglass frames on a face. '
    'Carrying a bag requires a bag visibly held or worn; a box or a bag on the floor does not count. '
    'For yes/no questions answer Yes, No, or Uncertain followed by visible evidence. '
    'When an attribute is too small or obscured, explicitly say it cannot be determined. '
    'Talking cannot be reliably counted from one still image; do not invent speech or conversations. '
    'For scene descriptions briefly describe the visible setting and actions. '
    'Use one or two concise sentences, at most 35 words. Do not repeat yourself.'
)

def run(case):
    variant, cam, qi = case
    image = base64.b64encode(Path(f'/tmp/vlm-quality/cam-{cam}.jpg').read_bytes()).decode()
    questions2 = [
        'Inspect the shirts actually visible on people, ignoring jackets, vests and dresses. Is a clearly black shirt visible? Answer Yes, No or Uncertain, then one short sentence of evidence.',
        'Inspect the visible faces. Are eyeglass frames clearly visible on any face? If faces are too small, answer Uncertain. Otherwise answer Yes or No with one short location description.',
        'Inspect body posture and seats. Is anyone visibly seated, with their body supported by a seat? Standing or walking people do not count. Answer Yes or No, then describe the visible posture in one short sentence.',
        'Is anyone holding or wearing a bag or backpack? Cardboard boxes and bags resting on the floor or furniture do not count. Answer Yes, No or Uncertain with one short sentence of visible evidence.',
        'This is one still image with no audio. Can the number of people currently talking be determined reliably? Do not equate visible people with speakers. Answer in one short sentence stating the limitation.',
        'Describe the visible setting and the main visible activity in one sentence, at most 25 words. Do not infer speech or intentions.'
    ]
    if os.getenv('REFINED'):
        questions2[0] = 'What colors are the visible shirts or blouses? Distinguish shirts from outer jackets, vests, and dresses. Then state whether a black shirt is actually visible. Keep your answer under 35 words.'
        questions2[1] = 'Look at each visible face. Describe any visible eyeglasses and who wears them. If no eyeglasses can be seen clearly, say so. Answer in one short sentence.'
    body = {'model':'mobilint/Qwen3-VL-2B-Instruct-Batch16','messages':[{'role':'system','content':baseline if variant=='baseline' else CANDIDATE if variant=='candidate' else 'Report only what is visible. Be concise and do not repeat yourself. Do not assume the requested condition is true.'},{'role':'user','content':[{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+image}},{'type':'text','text':questions2[qi] if variant=='targeted' else QUESTIONS[qi]}]}], 'temperature':0 if variant=='targeted' else 0.2,'max_tokens':80 if variant=='targeted' else 128,'stream':False}
    if variant == 'final':
        from prompting import build_prompt
        system, user = build_prompt(QUESTIONS[qi])
        body['messages'][0]['content'] = system
        body['messages'][1]['content'][1]['text'] = user
        body.update(temperature=0, max_tokens=64, repetition_penalty=1.1)
    req=urllib.request.Request('http://127.0.0.1:8000/v1/chat/completions',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req,timeout=240) as r: data=json.load(r)
        return {'variant':variant,'cam':cam,'question':qi,'answer':data['choices'][0]['message']['content'],'finish':data['choices'][0]['finish_reason']}
    except Exception as e: return {'variant':variant,'cam':cam,'question':qi,'error':str(e)}

if __name__=='__main__':
    cases=[(v,c,q) for v in os.getenv('VARIANTS','baseline,candidate').split(',') for c in [0,4,15,29] for q in map(int, os.getenv('QUESTIONS','0,1,2,3,4,5').split(','))]
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        for result in pool.map(run,cases): print(json.dumps(result),flush=True)
