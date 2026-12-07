from importlib.resources import files
from lxml import etree
from .models import Conversation, MessageNode, BranchSelection
from .exceptions import XMLValidationError
from .metadata_codec import write_extensions, read_attachments, write_message_fields, read_message_fields


def validate_xml(data):
    """Parse without external entities/network and perform real XSD validation."""
    if not isinstance(data, bytes):
        raise TypeError("XML input must be UTF-8 bytes")
    try:
        parser = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True,
                                 remove_comments=True, remove_pis=True)
        root = etree.fromstring(data, parser)
        if root.getroottree().docinfo.doctype:
            raise XMLValidationError("DOCTYPE is not supported")
        schema_data = files("conversation_store").joinpath("schemas/conversation.xsd").read_bytes()
        schema = etree.XMLSchema(etree.fromstring(schema_data))
        schema.assertValid(root)
        return root
    except (etree.LxmlError, ValueError) as exc:
        raise XMLValidationError(str(exc)) from exc


def to_xml(conversation):
    from .validation import validate_conversation
    validate_conversation(conversation)
    c = conversation
    root = etree.Element("conversation", id=c.id, pinned=str(c.pinned).lower(),
                         created_at=c.created_at, updated_at=c.updated_at)
    etree.SubElement(root, "title").text = c.title
    write_extensions(root, c)
    messages = etree.SubElement(root, "messages")
    for m in c.messages:
        attrs = dict(id=m.id, role=m.role, created_at=m.created_at)
        if m.parent_id is not None: attrs["parent_id"] = m.parent_id
        if m.state is not None: attrs["state"] = m.state
        element = etree.SubElement(messages, "message", **attrs)
        etree.SubElement(element, "content").text = m.content
        write_message_fields(element, m)
    selections = etree.SubElement(root, "selections")
    for choice in c.selections:
        attrs = {"child_id": choice.selected_child_id}
        if choice.parent_id is not None: attrs["parent_id"] = choice.parent_id
        etree.SubElement(selections, "selection", **attrs)
    data = etree.tostring(root, encoding="UTF-8", xml_declaration=True)
    validate_xml(data)
    return data


def from_xml(data):
    root = validate_xml(data)
    c = Conversation(id=root.get("id"), title=root.findtext("title") or "",
                     pinned=root.get("pinned").strip() in {"true", "1"},
                     created_at=root.get("created_at"), updated_at=root.get("updated_at"))
    c.attachments = read_attachments(root)
    c.messages = [MessageNode(id=e.get("id"), role=e.get("role"),
                  content=e.findtext("content") or "", parent_id=e.get("parent_id"),
                  state=e.get("state"), created_at=e.get("created_at"), **read_message_fields(e))
                  for e in root.find("messages")]
    c.selections = [BranchSelection(e.get("parent_id"), e.get("child_id"))
                    for e in root.find("selections")]
    c.validate()
    return c
