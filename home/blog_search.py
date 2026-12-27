import re
import math
import hashlib
from collections import defaultdict
from django.core.cache import cache
from .rag_chatbot import ai_chat

# Minimum confidence required for a local BM25 result to be returned without AI fallback
MIN_CONFIDENCE_THRESHOLD = 0.35
MIN_COVERAGE_THRESHOLD = 0.4

# Meaningful field weights for BM25
FIELD_WEIGHTS = {
    'title': 4.0,
    'category': 3.0,
    'excerpt': 2.0,
    'content': 1.0,
}

# General English suffix list for stemming
# Ordered by length to remove longest suffixes first
SUFFIXES = ['ing', 'ies', 'ied', 'es', 'ed', 's', 'y']

# Small concept mapping (not grammatical forms)
CONCEPT_MAP = {
    'insomnia': 'sleep',
    'nervous': 'anxiety',
    'worried': 'worry',
    'worrying': 'worry',
    'exhausted': 'burnout',
    'drained': 'burnout',
    'lonely': 'relationships',
    'isolated': 'relationships',
    'fail': 'failure',
    'failing': 'failure',
    'exam': 'academic',
    'test': 'academic',
    'finals': 'academic',
    'meditation': 'mindfulness',
    'breathing': 'mindfulness',
    'instagram': 'social media',
    'facebook': 'social media',
    'tiktok': 'social media',
    'putting off': 'procrastination',
}

STOP_WORDS = {
    'i', 'me', 'my', 'myself', 'we', 'our', 'ours', 'ourselves', 'you', "you're", "you've", "you'll", "you'd",
    'your', 'yours', 'yourself', 'yourselves', 'he', 'him', 'his', 'himself', 'she', "she's", 'her', 'hers',
    'herself', 'it', "it's", 'its', 'itself', 'they', 'them', 'their', 'theirs', 'themselves', 'what', 'which',
    'who', 'whom', 'this', 'that', "that'll", 'these', 'those', 'am', 'is', 'are', 'was', 'were', 'be', 'been',
    'being', 'have', 'has', 'had', 'having', 'do', 'does', 'did', 'doing', 'a', 'an', 'the', 'and', 'but', 'if',
    'or', 'because', 'as', 'until', 'while', 'of', 'at', 'by', 'for', 'with', 'about', 'against', 'between',
    'into', 'through', 'during', 'before', 'after', 'above', 'below', 'to', 'from', 'up', 'down', 'in', 'out',
    'on', 'off', 'over', 'under', 'again', 'further', 'then', 'once', 'here', 'there', 'when', 'where', 'why',
    'how', 'all', 'any', 'both', 'each', 'few', 'more', 'most', 'other', 'some', 'such', 'no', 'nor', 'not',
    'only', 'own', 'same', 'so', 'than', 'too', 'very', 's', 't', 'can', 'will', 'just', 'don', "don't", 'should',
    "should've", 'now', 'd', 'll', 'm', 'o', 're', 've', 'y', 'ain', 'aren', "aren't", 'couldn', "couldn't",
    'didn', "didn't", 'doesn', "doesn't", 'hadn', "hadn't", 'hasn', "hasn't", 'haven', "haven't", 'isn', "isn't",
    'ma', 'mightn', "mightn't", 'mustn', "mustn't", 'needn', "needn't", 'shan', "shan't", 'shouldn', "shouldn't",
    'wasn', "wasn't", 'weren', "weren't", 'won', "won't", 'wouldn', "wouldn't", 'make', 'feel', 'keep', 'keeps',
    'want', 'from', 'am', 'are', 'is', 'have', 'has', 'had', 'can', 'could', 'would', 'should', 'always',
    'seem', 'seems', 'make', 'makes', 'like', 'much', 'many', 'very', 'really'
}

def apply_stemming(word):
    """Apply generic English suffix removal."""
    if len(word) <= 3:
        return word
        
    for suffix in SUFFIXES:
        if word.endswith(suffix):
            stem = word[:-len(suffix)]
            if len(stem) >= 3:
                # Basic fix for doubled consonants (e.g., running -> runn -> run)
                if len(stem) >= 2 and stem[-1] == stem[-2] and stem[-1] not in ('l', 's', 'f'):
                    return stem[:-1]
                return stem
    return word

def normalize_text(text):
    """Normalize text using stemming and basic concept mappings."""
    text = text.lower()
    
    # Replace known multi-word concepts first
    for phrase, replacement in CONCEPT_MAP.items():
        if ' ' in phrase:
            text = text.replace(phrase, replacement)
            
    words = re.findall(r'\b[a-z0-9]+\b', text)
    
    normalized_words = []
    for word in words:
        if word in STOP_WORDS:
            continue
            
        # Check single word mappings
        if word in CONCEPT_MAP:
            mapped = CONCEPT_MAP[word]
            normalized_words.extend(mapped.split())
        else:
            # Apply generic stemming
            stem = apply_stemming(word)
            normalized_words.append(stem)
            
    return normalized_words

class BM25Search:
    def __init__(self, k1=1.5, b=0.75):
        self.k1 = k1
        self.b = b
        self.doc_lengths = {}
        self.avgdl = 0
        self.df = defaultdict(int)
        self.tf = defaultdict(lambda: defaultdict(float))
        self.idf = {}
        self.doc_count = 0
        self.docs = {}

    def fit(self, blog_objects):
        self.doc_count = len(blog_objects)
        if self.doc_count == 0:
            return
            
        total_len = 0
        
        for blog in blog_objects:
            doc_id = blog.id
            self.docs[doc_id] = blog
            
            # Extract and normalize fields
            title_tokens = normalize_text(blog.title)
            category_tokens = normalize_text(blog.get_category_display())
            excerpt_tokens = normalize_text(blog.excerpt)
            content_tokens = normalize_text(blog.content)
            
            doc_len = 0
            unique_terms = set()
            
            # Compute weighted TF
            for term in title_tokens:
                self.tf[doc_id][term] += FIELD_WEIGHTS['title']
                doc_len += FIELD_WEIGHTS['title']
                unique_terms.add(term)
                
            for term in category_tokens:
                self.tf[doc_id][term] += FIELD_WEIGHTS['category']
                doc_len += FIELD_WEIGHTS['category']
                unique_terms.add(term)
                
            for term in excerpt_tokens:
                self.tf[doc_id][term] += FIELD_WEIGHTS['excerpt']
                doc_len += FIELD_WEIGHTS['excerpt']
                unique_terms.add(term)
                
            for term in content_tokens:
                self.tf[doc_id][term] += FIELD_WEIGHTS['content']
                doc_len += FIELD_WEIGHTS['content']
                unique_terms.add(term)
                
            self.doc_lengths[doc_id] = doc_len
            total_len += doc_len
            
            for term in unique_terms:
                self.df[term] += 1
                
        self.avgdl = total_len / self.doc_count if self.doc_count > 0 else 0
        
        for term, freq in self.df.items():
            # Standard BM25 IDF
            self.idf[term] = math.log(1 + (self.doc_count - freq + 0.5) / (freq + 0.5))

    def search(self, query_tokens):
        scores = {}
        coverage = {}
        
        if not query_tokens:
            return scores, coverage
            
        unique_query_tokens = set(query_tokens)
        
        for doc_id in self.docs.keys():
            score = 0.0
            terms_matched = 0
            
            for term in unique_query_tokens:
                if term in self.tf[doc_id]:
                    tf = self.tf[doc_id][term]
                    idf = self.idf.get(term, 0)
                    dl = self.doc_lengths.get(doc_id, 0)
                    
                    numerator = tf * (self.k1 + 1)
                    denominator = tf + self.k1 * (1 - self.b + self.b * (dl / self.avgdl))
                    
                    score += idf * (numerator / denominator)
                    terms_matched += 1
            
            if score > 0:
                scores[doc_id] = score
                coverage[doc_id] = terms_matched / len(unique_query_tokens)
                
        return scores, coverage

def needs_semantic_rescue(query, query_tokens, scores, coverage_dict, top_doc_id):
    """Determine if local search results are weak enough to need AI semantic rescue."""
    # Natural language query with multiple meaningful words
    if len(query_tokens) >= 2 and len(query.split()) >= 4:
        if not top_doc_id:
            return True
            
        top_score = scores.get(top_doc_id, 0)
        top_coverage = coverage_dict.get(top_doc_id, 0)
        
        if top_score < MIN_CONFIDENCE_THRESHOLD or top_coverage < MIN_COVERAGE_THRESHOLD:
            return True
            
        # Need high coverage for natural sentences
        if top_coverage < 0.8:
            return True
            
    return False

def semantic_rescue(query, blog_objects):
    """Use AI to find relevant blogs for natural language queries."""
    if not blog_objects:
        return []
        
    blog_context = []
    for b in blog_objects:
        blog_context.append(f"ID: {b.id} | Title: {b.title} | Category: {b.get_category_display()} | Excerpt: {b.excerpt}")
        
    context_str = "\n".join(blog_context)
    
    system_prompt = """You are a smart search indexer for a mental health platform.
Your task is to match a user's natural language search query to the most relevant Blog articles from the provided list.

RULES:
1. Choose ONLY from the supplied Blog IDs.
2. Use query meaning, not only exact word overlap.
3. Return ONLY clearly relevant articles that directly address the user's intent.
4. Return NONE for unrelated queries (e.g. programming, weather, cooking).
5. DO NOT diagnose.
6. DO NOT give medical advice.
7. DO NOT answer the patient's question.
8. Output ONLY the format: MATCHES: id1,id2 OR NONE. No other text."""

    user_prompt = f"""Search Query: "{query}"

Available Blogs:
{context_str}

Which of these existing Blog articles directly match the user's search intent?"""

    try:
        response = ai_chat(system_prompt, user_prompt)
        
        if not response:
            return []
            
        response = response.strip().upper()
        if response == 'NONE':
            return []
            
        if response.startswith('MATCHES:'):
            ids_str = response.replace('MATCHES:', '').strip()
            if not ids_str:
                return []
                
            # Parse IDs and filter valid ones
            valid_ids = {str(b.id) for b in blog_objects}
            extracted_ids = [i.strip() for i in ids_str.split(',') if i.strip()]
            
            matched_blogs = []
            for b in blog_objects:
                if str(b.id) in extracted_ids and str(b.id) in valid_ids:
                    matched_blogs.append(b)
            return matched_blogs
            
    except Exception as e:
        print(f"Semantic rescue failed: {e}")
        
    return None

def generate_cache_key(query, published_blogs):
    """Generate a unique cache key based on query and current blog state."""
    normalized_query = " ".join(normalize_text(query))
    # Create hash of blog IDs and update times to invalidate cache if blogs change
    blog_state = ",".join(sorted([f"{b.id}:{b.updated_at.timestamp()}" for b in published_blogs]))
    key_string = f"blog_search_{normalized_query}_{blog_state}"
    return hashlib.md5(key_string.encode('utf-8')).hexdigest()

def search_blogs(query, published_blogs):
    """
    Search published blogs using BM25 and fallback to Semantic Rescue.
    Returns ranked QuerySet-like list of blogs or empty list.
    """
    if query is None or not query.strip():
        return list(published_blogs)
        
    if not published_blogs:
        return list(published_blogs)
        
    query_tokens = normalize_text(query[:300]) # Limit query length for safety
    if not query_tokens:
        return []
        
    blog_objects = list(published_blogs)
    
    # 1. Check cache for this query state
    cache_key = generate_cache_key(query, blog_objects)
    cached_result_ids = cache.get(cache_key)
    
    if cached_result_ids is not None:
        if not cached_result_ids:
            return []
        # Reconstruct list maintaining order
        id_to_blog = {b.id: b for b in blog_objects}
        return [id_to_blog[i] for i in cached_result_ids if i in id_to_blog]
        
    # 2. Local BM25 Search
    bm25 = BM25Search()
    bm25.fit(blog_objects)
    scores, coverage = bm25.search(query_tokens)
    
    top_doc_id = None
    if scores:
        top_doc_id = max(scores.items(), key=lambda x: x[1])[0]
        
    # 3. Determine if Semantic Rescue is needed
    if needs_semantic_rescue(query, query_tokens, scores, coverage, top_doc_id):
        semantic_results = semantic_rescue(query, blog_objects)
        
        # If semantic rescue returns a valid list (including empty list for NONE), use it
        if semantic_results is not None:
            result_ids = [b.id for b in semantic_results]
            cache.set(cache_key, result_ids, timeout=86400) # Cache for 24 hours
            
            # Print report for testing
            print(f"--- Search Report ---")
            print(f"Query: {query}")
            print(f"Normalized: {query_tokens}")
            top_local = [b for b in blog_objects if b.id == top_doc_id] if top_doc_id else None
            top_title = top_local[0].title if top_local else "None"
            print(f"Local top result: {top_title}")
            print(f"Local score: {scores.get(top_doc_id, 0):.2f} / coverage: {coverage.get(top_doc_id, 0):.2f}")
            print(f"Semantic rescue used? Yes")
            print(f"Final result(s): {[b.title for b in semantic_results]}")
            
            return semantic_results
            
    # 4. Fallback to local search if no rescue or rescue failed
    scored_blogs = []
    for doc_id, score in scores.items():
        if score >= MIN_CONFIDENCE_THRESHOLD and coverage.get(doc_id, 0) >= MIN_COVERAGE_THRESHOLD:
            for blog in blog_objects:
                if blog.id == doc_id:
                    scored_blogs.append((score, blog))
                    break
                    
    # Sort by score descending
    scored_blogs.sort(key=lambda x: x[0], reverse=True)
    final_results = [blog for score, blog in scored_blogs[:5]]
    
    # Cache local results
    cache.set(cache_key, [b.id for b in final_results], timeout=86400)
    
    # Print report for testing
    print(f"--- Search Report ---")
    print(f"Query: {query}")
    print(f"Normalized: {query_tokens}")
    top_title = final_results[0].title if final_results else "None"
    print(f"Local top result: {top_title}")
    top_doc_id = final_results[0].id if final_results else None
    print(f"Local score: {scores.get(top_doc_id, 0):.2f} / coverage: {coverage.get(top_doc_id, 0):.2f}")
    print(f"Semantic rescue used? No")
    print(f"Final result(s): {[b.title for b in final_results]}")
    
    return final_results
