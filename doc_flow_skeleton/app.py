from flask import Flask, request, jsonify

app = Flask(__name__)

documents = {}

@app.route('/documents', methods=['GET'])
def list_documents():
    return jsonify(list(documents.keys()))

@app.route('/documents/<doc_id>', methods=['GET'])
def get_document(doc_id):
    doc = documents.get(doc_id)
    if doc is None:
        return jsonify({'error': 'not found'}), 404
    return jsonify({'id': doc_id, 'content': doc})

@app.route('/documents', methods=['POST'])
def add_document():
    data = request.json
    doc_id = data.get('id')
    content = data.get('content', '')
    if not doc_id:
        return jsonify({'error': 'id required'}), 400
    documents[doc_id] = content
    return jsonify({'status': 'created', 'id': doc_id}), 201

if __name__ == '__main__':
    app.run(debug=True)
